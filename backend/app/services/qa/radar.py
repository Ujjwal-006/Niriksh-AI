from collections import defaultdict
import csv
from datetime import datetime
import io
import math
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation, Message
from app.models.qa import KnowledgeGap, QAComplianceCheck, QAEvaluation
from app.models.user import Team, User


def compute_resolution_status(
    conv: Conversation, ev: QAEvaluation | None
) -> str:
    if conv.status == "escalated":
        return "escalated"
    if conv.status in ("active", "paused"):
        return "unresolved"
    res_quality = (ev.sub_scores or {}).get("resolution_quality") if ev else None
    if res_quality is not None and res_quality < 18.0:
        return "low_resolution"
    return "resolved"


def compute_auto_flags(
    conv: Conversation,
    ev: QAEvaluation | None,
    checks: list[QAComplianceCheck],
    messages: list[Message],
) -> list[str]:
    auto_flags: list[str] = []

    has_rule_violation = bool(ev and ev.flags and len(ev.flags) > 0) or any(
        not c.passed for c in checks
    )
    if has_rule_violation:
        auto_flags.append("compliance_violation")

    if ev and ev.overall_score is not None and ev.overall_score < 75.0:
        auto_flags.append("low_qa_score")

    sent = (conv.overall_sentiment or "").lower()
    has_neg_turn = any(
        (m.sentiment_score is not None and m.sentiment_score <= -0.35)
        or (m.sentiment or "").lower() in ("angry", "frustrated", "negative")
        for m in messages
    )
    if sent in ("angry", "frustrated", "negative") or has_neg_turn:
        auto_flags.append("high_negative_sentiment")

    res_status = compute_resolution_status(conv, ev)
    if res_status in ("unresolved", "low_resolution", "escalated"):
        auto_flags.append("unresolved_issue")

    missing_disc = any(
        (not c.passed) and c.category in ("mandatory_disclosure", "missing_statement")
        for c in checks
    )
    if not missing_disc and ev and ev.flags:
        missing_disc = any(
            "disclosure" in f.lower() or "statement" in f.lower() for f in ev.flags
        )
    if missing_disc:
        auto_flags.append("missing_disclosure")

    return auto_flags


def _load_scoped_dataset(
    db: Session, current_user: User
) -> tuple[
    list[Conversation],
    dict[uuid.UUID, QAEvaluation],
    dict[uuid.UUID, User],
    dict[uuid.UUID, Team],
    dict[uuid.UUID, list[QAComplianceCheck]],
    dict[uuid.UUID, list[Message]],
]:
    conv_stmt = select(Conversation).order_by(Conversation.started_at.desc())
    if current_user.role == "agent":
        conv_stmt = conv_stmt.where(Conversation.agent_id == current_user.id)

    conversations = list(db.scalars(conv_stmt).all())
    conv_ids = {c.id for c in conversations}

    all_evals = (
        list(
            db.scalars(
                select(QAEvaluation)
                .where(QAEvaluation.conversation_id.in_(conv_ids))
                .order_by(QAEvaluation.evaluation_version.desc())
            ).all()
        )
        if conv_ids
        else []
    )

    latest_eval_by_conv: dict[uuid.UUID, QAEvaluation] = {}
    for ev in all_evals:
        if ev.conversation_id not in latest_eval_by_conv:
            latest_eval_by_conv[ev.conversation_id] = ev

    eval_ids = {ev.id for ev in latest_eval_by_conv.values()}
    checks_by_eval: dict[uuid.UUID, list[QAComplianceCheck]] = defaultdict(list)
    if eval_ids:
        for chk in db.scalars(
            select(QAComplianceCheck).where(
                QAComplianceCheck.evaluation_id.in_(eval_ids)
            )
        ).all():
            checks_by_eval[chk.evaluation_id].append(chk)

    msgs_by_conv: dict[uuid.UUID, list[Message]] = defaultdict(list)
    if conv_ids:
        for m in db.scalars(
            select(Message)
            .where(Message.conversation_id.in_(conv_ids))
            .order_by(Message.timestamp.asc())
        ).all():
            msgs_by_conv[m.conversation_id].append(m)

    users_by_id = {u.id: u for u in db.scalars(select(User)).all()}
    teams_by_id = {t.id: t for t in db.scalars(select(Team)).all()}

    return (
        conversations,
        latest_eval_by_conv,
        users_by_id,
        teams_by_id,
        checks_by_eval,
        msgs_by_conv,
    )


def build_radar_queue(
    db: Session,
    current_user: User,
    q: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    agent_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
    min_score: float | None = None,
    max_score: float | None = None,
    has_violations: bool | None = None,
    sentiment: str | None = None,
    resolution_status: str | None = None,
    evaluation_status: str | None = None,
    priority_only: str | None = None,
    sort_by: str = "priority",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    (
        conversations,
        eval_by_conv,
        users_by_id,
        teams_by_id,
        checks_by_eval,
        msgs_by_conv,
    ) = _load_scoped_dataset(db, current_user)

    # Identify bottom 5-10% (bottom decile) of scored evaluations across scoped conversations
    scored_pairs = sorted(
        [
            (ev.overall_score, conv.id)
            for conv in conversations
            for ev in [eval_by_conv.get(conv.id)]
            if ev is not None and ev.overall_score is not None
        ],
        key=lambda x: x[0],
    )
    bottom_count = max(1, math.ceil(0.10 * len(scored_pairs))) if scored_pairs else 0
    bottom_conv_ranks: dict[uuid.UUID, int] = {
        cid: idx + 1 for idx, (_, cid) in enumerate(scored_pairs[:bottom_count])
    }
    bottom_cutoff_score: float | None = (
        scored_pairs[bottom_count - 1][0] if bottom_count > 0 else None
    )

    records: list[dict[str, Any]] = []
    needle = q.strip().lower() if q else ""

    for conv in conversations:
        ev = eval_by_conv.get(conv.id)
        agent = users_by_id.get(conv.agent_id) if conv.agent_id else None
        team = teams_by_id.get(agent.team_id) if (agent and agent.team_id) else None
        checks = checks_by_eval.get(ev.id, []) if ev else []
        messages = msgs_by_conv.get(conv.id, [])

        auto_flags = compute_auto_flags(conv, ev, checks, messages)
        res_status = compute_resolution_status(conv, ev)
        conv_sentiment = (conv.overall_sentiment or "neutral").lower()
        overall_score = ev.overall_score if ev else None
        flags = list(ev.flags or []) if ev else []
        is_bottom_decile = conv.id in bottom_conv_ranks
        priority_rank = bottom_conv_ranks.get(conv.id)

        # Priority score for sorting bottom 5-10% & high-risk tickets first
        priority_score = (
            (1000 if is_bottom_decile else 0)
            + (len(auto_flags) * 50)
            + (len(flags) * 40)
            + (100 - overall_score if overall_score is not None else 25)
        )

        # Apply filters
        ref_date = ev.created_at if ev else conv.started_at
        if date_from and ref_date < date_from:
            continue
        if date_to and ref_date > date_to:
            continue
        if agent_id and conv.agent_id != agent_id:
            continue
        if team_id and (agent is None or agent.team_id != team_id):
            continue
        if min_score is not None and (overall_score is None or overall_score < min_score):
            continue
        if max_score is not None and (overall_score is None or overall_score > max_score):
            continue
        if has_violations is True and len(flags) == 0 and "compliance_violation" not in auto_flags:
            continue
        if has_violations is False and (len(flags) > 0 or "compliance_violation" in auto_flags):
            continue
        if sentiment and sentiment != "all" and conv_sentiment != sentiment.lower():
            continue
        if resolution_status and resolution_status != "all" and res_status != resolution_status:
            continue
        if evaluation_status and evaluation_status != "all":
            ev_st = ev.evaluation_status if ev else "not_evaluated"
            rev_st = ev.human_review_status if ev else "pending_review"
            if ev_st != evaluation_status and rev_st != evaluation_status:
                continue
        if priority_only == "bottom_10_pct" and not is_bottom_decile:
            continue
        if priority_only == "auto_flagged" and len(auto_flags) == 0:
            continue

        ticket_id = (
            f"QA-{str(ev.id).split('-')[0].upper()}-v{ev.evaluation_version}"
            if ev
            else f"CONV-{str(conv.id).split('-')[0].upper()}"
        )
        if needle:
            haystack = " ".join(
                [
                    str(conv.id),
                    conv.customer_id,
                    conv.customer_name,
                    ticket_id,
                    agent.name if agent else "",
                    team.name if team else "",
                    " ".join(flags),
                    " ".join(auto_flags),
                ]
            ).lower()
            if needle not in haystack:
                continue

        records.append(
            {
                "evaluation_id": str(ev.id) if ev else None,
                "ticket_id": ticket_id,
                "conversation_id": str(conv.id),
                "customer_id": conv.customer_id,
                "customer_name": conv.customer_name,
                "agent_id": str(agent.id) if agent else None,
                "agent_name": agent.name if agent else "Unassigned",
                "team_id": str(team.id) if team else None,
                "team_name": team.name if team else "Unassigned",
                "date": ref_date.isoformat(),
                "overall_score": overall_score,
                "compliance_flags": flags,
                "auto_flags": auto_flags,
                "compliance_status": (
                    "flagged" if (flags or "compliance_violation" in auto_flags) else "compliant"
                ),
                "sentiment": conv_sentiment,
                "resolution_status": res_status,
                "evaluation_status": ev.evaluation_status if ev else "not_evaluated",
                "human_review_status": ev.human_review_status if ev else "pending_review",
                "risk_level": ev.risk_level if ev else ("high" if auto_flags else "low"),
                "is_bottom_decile": is_bottom_decile,
                "priority_rank": priority_rank,
                "priority_score": round(priority_score, 2),
                "evaluation_version": ev.evaluation_version if ev else 0,
            }
        )

    reverse = sort_dir.lower() != "asc"
    if sort_by == "score":
        records.sort(
            key=lambda r: r["overall_score"] if r["overall_score"] is not None else -1.0,
            reverse=reverse,
        )
    elif sort_by == "date":
        records.sort(key=lambda r: r["date"], reverse=reverse)
    elif sort_by == "agent":
        records.sort(key=lambda r: r["agent_name"].lower(), reverse=reverse)
    elif sort_by == "violations":
        records.sort(key=lambda r: len(r["compliance_flags"]), reverse=reverse)
    else:
        records.sort(key=lambda r: r["priority_score"], reverse=reverse)

    total = len(records)
    total_pages = max(1, math.ceil(total / page_size))
    safe_page = max(1, min(page, total_pages))
    start = (safe_page - 1) * page_size
    paged_items = records[start : start + page_size]

    return {
        "items": paged_items,
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
        "bottom_decile_cutoff_score": bottom_cutoff_score,
        "bottom_decile_count": bottom_count,
    }


def build_radar_analytics(db: Session, current_user: User) -> dict[str, Any]:
    (
        conversations,
        eval_by_conv,
        users_by_id,
        teams_by_id,
        checks_by_eval,
        msgs_by_conv,
    ) = _load_scoped_dataset(db, current_user)

    evaluations = list(eval_by_conv.values())
    scored = [ev.overall_score for ev in evaluations if ev.overall_score is not None]
    avg_qa_score = round(sum(scored) / len(scored), 1) if scored else None
    total_violations = sum(len(ev.flags or []) for ev in evaluations)

    low_res_count = 0
    high_risk_count = 0
    awaiting_review = 0

    for conv in conversations:
        ev = eval_by_conv.get(conv.id)
        checks = checks_by_eval.get(ev.id, []) if ev else []
        messages = msgs_by_conv.get(conv.id, [])
        res_st = compute_resolution_status(conv, ev)
        auto_flags = compute_auto_flags(conv, ev, checks, messages)

        if res_st in ("unresolved", "low_resolution", "escalated"):
            low_res_count += 1
        if (
            (ev and ev.risk_level in ("high", "critical"))
            or (ev and ev.overall_score is not None and ev.overall_score < 75.0)
            or len(auto_flags) >= 2
        ):
            high_risk_count += 1
        if ev and (
            ev.evaluation_status in ("awaiting_review", "queued", "processing")
            or (ev.evaluation_status == "completed" and ev.human_review_status == "pending_review")
        ):
            awaiting_review += 1

    low_resolution_rate = (
        round((low_res_count / len(conversations)) * 100.0, 1)
        if conversations
        else 0.0
    )

    # Daily trends: QA score, Compliance rate, First-Contact Resolution (FCR)
    qa_by_day: dict[str, list[float]] = defaultdict(list)
    comp_by_day: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "total": 0, "violations": 0})
    fcr_by_day: dict[str, dict[str, int]] = defaultdict(lambda: {"fcr": 0, "total": 0})

    for conv in sorted(conversations, key=lambda c: c.started_at):
        ev = eval_by_conv.get(conv.id)
        day_label = (ev.created_at if ev else conv.started_at).strftime("%b %d")
        fcr_by_day[day_label]["total"] += 1
        if compute_resolution_status(conv, ev) == "resolved":
            fcr_by_day[day_label]["fcr"] += 1

        if ev:
            if ev.overall_score is not None:
                qa_by_day[day_label].append(ev.overall_score)
            comp_by_day[day_label]["total"] += 1
            if not (ev.flags and len(ev.flags) > 0):
                comp_by_day[day_label]["passed"] += 1
            comp_by_day[day_label]["violations"] += len(ev.flags or [])

    qa_score_trend = [
        {"label": day, "score": round(sum(vals) / len(vals), 1), "count": len(vals)}
        for day, vals in qa_by_day.items()
    ]
    compliance_trend = [
        {
            "label": day,
            "compliance_rate": round((bucket["passed"] / bucket["total"]) * 100.0, 1),
            "violations": bucket["violations"],
        }
        for day, bucket in comp_by_day.items()
        if bucket["total"] > 0
    ]
    fcr_trend = [
        {
            "label": day,
            "fcr_rate": round((bucket["fcr"] / bucket["total"]) * 100.0, 1),
            "resolved_count": bucket["fcr"],
        }
        for day, bucket in fcr_by_day.items()
        if bucket["total"] > 0
    ]

    # Agent leaderboard & Team performance
    agent_convs: dict[uuid.UUID, list[Conversation]] = defaultdict(list)
    for conv in conversations:
        if conv.agent_id:
            agent_convs[conv.agent_id].append(conv)

    target_users = (
        [users_by_id[current_user.id]]
        if current_user.role == "agent" and current_user.id in users_by_id
        else [
            u
            for u in users_by_id.values()
            if u.role == "agent" or u.id in agent_convs
        ]
    )

    agent_leaderboard: list[dict[str, Any]] = []
    team_buckets: dict[str, dict[str, Any]] = {}

    for u in target_users:
        convs = agent_convs.get(u.id, [])
        if current_user.role in ("manager", "admin") and u.role == "admin" and not convs:
            continue

        ev_list = [eval_by_conv[c.id] for c in convs if c.id in eval_by_conv]
        scores = [e.overall_score for e in ev_list if e.overall_score is not None]
        avg_qa = round(sum(scores) / len(scores), 1) if scores else None
        compliant_cnt = sum(1 for e in ev_list if not (e.flags and len(e.flags) > 0))
        comp_rate = round((compliant_cnt / len(ev_list)) * 100.0, 1) if ev_list else None
        resolved_cnt = sum(
            1 for c in convs if compute_resolution_status(c, eval_by_conv.get(c.id)) == "resolved"
        )
        res_rate = round((resolved_cnt / len(convs)) * 100.0, 1) if convs else None
        viol_cnt = sum(len(e.flags or []) for e in ev_list)

        team_obj = teams_by_id.get(u.team_id) if u.team_id else None
        team_name = team_obj.name if team_obj else "Unassigned"
        team_key = str(team_obj.id) if team_obj else "unassigned"

        agent_leaderboard.append(
            {
                "agent_id": str(u.id),
                "agent_name": u.name,
                "email": u.email,
                "role": u.role,
                "team_id": str(team_obj.id) if team_obj else None,
                "team_name": team_name,
                "qa_score": avg_qa,
                "compliance_rate": comp_rate,
                "resolution_rate": res_rate,
                "violation_count": viol_cnt,
                "conversation_count": len(convs),
                "trend": [round(s, 1) for s in scores[-6:]],
            }
        )

        tb = team_buckets.setdefault(
            team_key,
            {
                "team_id": str(team_obj.id) if team_obj else None,
                "team_name": team_name,
                "agents": set(),
                "conversations": 0,
                "evaluated": 0,
                "scores": [],
                "compliant": 0,
                "resolved": 0,
                "violations": 0,
            },
        )
        tb["agents"].add(u.id)
        tb["conversations"] += len(convs)
        tb["evaluated"] += len(ev_list)
        tb["scores"].extend(scores)
        tb["compliant"] += compliant_cnt
        tb["resolved"] += resolved_cnt
        tb["violations"] += viol_cnt

    agent_leaderboard.sort(
        key=lambda a: (a["qa_score"] if a["qa_score"] is not None else -1.0, a["conversation_count"]),
        reverse=True,
    )

    team_performance = [
        {
            "team_id": tb["team_id"],
            "team_name": tb["team_name"],
            "agent_count": len(tb["agents"]),
            "conversation_count": tb["conversations"],
            "evaluated_count": tb["evaluated"],
            "avg_qa_score": round(sum(tb["scores"]) / len(tb["scores"]), 1) if tb["scores"] else None,
            "compliance_rate": round((tb["compliant"] / tb["evaluated"]) * 100.0, 1) if tb["evaluated"] else None,
            "resolution_rate": round((tb["resolved"] / tb["conversations"]) * 100.0, 1) if tb["conversations"] else None,
            "violation_count": tb["violations"],
        }
        for tb in team_buckets.values()
    ]

    # Sentiment breakdown
    pos = sum(1 for c in conversations if (c.overall_sentiment or "").lower() == "positive")
    neu = sum(
        1
        for c in conversations
        if (c.overall_sentiment or "neutral").lower() in ("neutral", "concerned", "")
    )
    neg = sum(
        1
        for c in conversations
        if (c.overall_sentiment or "").lower() in ("negative", "frustrated", "angry")
    )

    # Knowledge gaps report
    gaps = list(
        db.scalars(
            select(KnowledgeGap).order_by(
                KnowledgeGap.occurrence_count.desc(), KnowledgeGap.updated_at.desc()
            )
        ).all()
    )
    gap_summary = {
        "total_gaps": len(gaps),
        "open_gaps": sum(1 for g in gaps if g.status == "open"),
        "total_occurrences": sum(g.occurrence_count for g in gaps),
        "top_gaps": [
            {
                "id": str(g.id),
                "topic": g.topic,
                "sample_query": g.sample_query,
                "occurrence_count": g.occurrence_count,
                "avg_retrieval_confidence": g.avg_retrieval_confidence,
                "status": g.status,
            }
            for g in gaps[:5]
        ],
    }

    priority_queue = build_radar_queue(
        db=db,
        current_user=current_user,
        sort_by="priority",
        sort_dir="desc",
        page=1,
        page_size=5,
    )

    return {
        "data_source": "database",
        "total_conversations": len(conversations),
        "evaluated_conversations": len(evaluations),
        "average_qa_score": avg_qa_score,
        "compliance_violations": total_violations,
        "low_resolution_rate": low_resolution_rate,
        "high_risk_conversations": high_risk_count,
        "awaiting_review": awaiting_review,
        "qa_score_trend": qa_score_trend,
        "compliance_trend": compliance_trend,
        "fcr_trend": fcr_trend,
        "agent_performance": [
            {
                "agent_name": a["agent_name"],
                "qa_score": a["qa_score"] if a["qa_score"] is not None else 0.0,
                "conversations": a["conversation_count"],
            }
            for a in agent_leaderboard
        ],
        "agent_leaderboard": agent_leaderboard,
        "team_performance": team_performance,
        "sentiment_breakdown": {
            "positive": pos,
            "neutral": neu,
            "negative": neg,
        },
        "knowledge_gap_summary": gap_summary,
        "priority_tickets": priority_queue["items"],
    }


def export_radar_csv(items: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Ticket ID",
            "Conversation ID",
            "Customer ID",
            "Customer Name",
            "Agent",
            "Team",
            "Date",
            "Overall Score",
            "Compliance Status",
            "Compliance Flags",
            "Auto Flags",
            "Sentiment",
            "Resolution Status",
            "Evaluation Status",
            "Human Review Status",
            "Bottom 10% Priority",
        ]
    )
    for item in items:
        writer.writerow(
            [
                item["ticket_id"],
                item["conversation_id"],
                item["customer_id"],
                item["customer_name"],
                item["agent_name"],
                item["team_name"],
                item["date"],
                item["overall_score"] if item["overall_score"] is not None else "",
                item["compliance_status"],
                "; ".join(item["compliance_flags"]),
                "; ".join(item["auto_flags"]),
                item["sentiment"],
                item["resolution_status"],
                item["evaluation_status"],
                item["human_review_status"],
                "YES" if item["is_bottom_decile"] else "NO",
            ]
        )
    return buf.getvalue()
