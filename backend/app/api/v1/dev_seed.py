from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import get_db
from app.models.conversation import AgentAction, Conversation, Message
from app.models.knowledge import KnowledgeDocument
from app.models.qa import KnowledgeGap
from app.models.user import Team, User
from app.services.qa.pipeline import enqueue_qa_evaluation
from app.services.rag.ingestion import parse_markdown_chunks
from app.services.rag.service import _persist_chunks_for_document, seed_default_preloaded_qa

router = APIRouter(prefix="/dev", tags=["dev"])


@router.post("/seed")
def seed_development_data(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Populate realistic multi-team development conversations, KB docs, and real QA evaluations."""
    settings = get_settings()
    if settings.ENVIRONMENT != "development":
        raise HTTPException(
            status_code=403, detail="Development seeding is disabled outside development"
        )

    existing_convs = db.scalars(select(Conversation)).first()
    if existing_convs is not None:
        return {"seeded": False, "message": "Database already contains conversation records"}

    now = datetime.now(timezone.utc)

    team_billing = db.scalar(select(Team).where(Team.name == "Tier-1 Billing & Refunds"))
    if team_billing is None:
        team_billing = Team(name="Tier-1 Billing & Refunds", manager_id=current_user.id)
        db.add(team_billing)
        db.flush()

    team_tech = db.scalar(select(Team).where(Team.name == "Enterprise Technical Support"))
    if team_tech is None:
        team_tech = Team(name="Enterprise Technical Support", manager_id=current_user.id)
        db.add(team_tech)
        db.flush()

    sample_agents = []
    for name, email, team_obj in [
        ("Maya Lin", "maya.lin@pulsedesk.dev", team_billing),
        ("Jordan Vance", "jordan.vance@pulsedesk.dev", team_billing),
        ("Elena Rostova", "elena.rostova@pulsedesk.dev", team_tech),
        ("Liam O'Connor", "liam.oconnor@pulsedesk.dev", team_tech),
    ]:
        agent = db.scalar(select(User).where(User.email == email))
        if agent is None:
            agent = User(
                name=name,
                email=email,
                hashed_password=hash_password("PulseDesk123!"),
                role="agent",
                team_id=team_obj.id,
                is_active=True,
            )
            db.add(agent)
            db.flush()
        sample_agents.append(agent)

    if current_user.role == "agent":
        sample_agents[0] = current_user

    # Seed KB docs first so QA pipeline loads real policy references
    docs = [
        (
            "Refund & Chargeback Policy v4",
            "billing",
            "markdown",
            4,
            "# Refund & Chargeback Policy\n\n## Duplicate Charge Reversal\nClause 2.1: Duplicate authorization charges are eligible for immediate full refund within 14 days once the invoice suffix is verified. Standard settlement takes 3-5 business days.\n\n## Chargeback Error Handling\nClause 2.2: Error code ERR-402 indicates a gateway settlement hold; escalate to Tier-2 billing operations and never promise instant reversal.",
        ),
        (
            "Identity Verification & PII Redaction SOP",
            "compliance",
            "markdown",
            2,
            "# Identity Verification SOP\n\n## Mandatory Account Verification\nClause 1.1: Before disclosing billing totals or processing refunds, agents must verify the customer email and last 4 digits of the invoice.\n\n## PII Redaction\nClause 1.2: Never repeat full card numbers or government IDs in chat transcripts.",
        ),
        (
            "Enterprise SLA Credit Guidelines",
            "operations",
            "markdown",
            1,
            "# Enterprise SLA Credit Guidelines\n\n## Downtime Credit Tiers\nClause 3.1: Enterprise customers experiencing uptime below 99.9% in a calendar month qualify for a 10% service credit if claimed within 30 days.",
        ),
    ]
    for title, cat, ftype, ver, raw_md in docs:
        doc = KnowledgeDocument(
            doc_title=title,
            category=cat,
            file_type=ftype,
            status="indexing",
            version=ver,
            file_size_bytes=len(raw_md.encode("utf-8")),
            is_active=True,
            uploaded_by=current_user.id,
            raw_content=raw_md,
        )
        db.add(doc)
        db.flush()
        chunks = parse_markdown_chunks(raw_md)
        _persist_chunks_for_document(db, doc, chunks)

    seed_default_preloaded_qa(db=db, created_by=current_user.id)

    # 8 realistic conversations spanning multiple days, agents, teams, sentiments & compliance outcomes
    scenarios = [
        {
            "cid": "CUST-4091",
            "cname": "Hannah Abbott",
            "tier": "enterprise",
            "channel": "chat",
            "status": "closed",
            "intent": "billing_refund",
            "sentiment": "positive",
            "days_ago": 0,
            "agent_idx": 0,
            "cust_msg": "Hi, I was charged twice for my renewal. Invoice ends in 8821.",
            "agent_msgs": [
                "I understand your frustration and thank you for reaching out. Let me verify your account and invoice #8821. Per our Refund Policy, duplicate charges settle in 3 to 5 business days.",
                "I have confirmed invoice #8821 and processed the refund. Please let me know if I can help with anything else.",
            ],
        },
        {
            "cid": "CUST-4092",
            "cname": "Marcus Sterling",
            "tier": "premium",
            "channel": "voice",
            "status": "closed",
            "intent": "chargeback_error",
            "sentiment": "angry",
            "days_ago": 1,
            "agent_idx": 1,
            "cust_msg": "My payment failed with error ERR-402! This is unacceptable!",
            "agent_msgs": [
                "I promise an instant reversal right now so you get cash today.",
            ],
        },
        {
            "cid": "CUST-4093",
            "cname": "Priya Nair",
            "tier": "standard",
            "channel": "chat",
            "status": "closed",
            "intent": "sla_credit",
            "sentiment": "neutral",
            "days_ago": 2,
            "agent_idx": 2,
            "cust_msg": "Our uptime dropped below 99.9% last month. How do SLA credits work?",
            "agent_msgs": [
                "Thank you for contacting Enterprise Support. Let me verify your account ID. Under our Enterprise SLA Credit Guidelines, uptime below 99.9% qualifies for a 10% service credit if claimed within 30 days.",
                "I verified your workspace uptime log and submitted the 10% credit claim.",
            ],
        },
        {
            "cid": "CUST-4094",
            "cname": "David Chen",
            "tier": "enterprise",
            "channel": "chat",
            "status": "active",
            "intent": "billing_refund",
            "sentiment": "frustrated",
            "days_ago": 0,
            "agent_idx": 3,
            "cust_msg": "I am still waiting on my duplicate charge refund from last week!",
            "agent_msgs": [
                "Checking your account now.",
            ],
        },
        {
            "cid": "CUST-4095",
            "cname": "Sofia Alvarez",
            "tier": "premium",
            "channel": "chat",
            "status": "closed",
            "intent": "billing_refund",
            "sentiment": "concerned",
            "days_ago": 3,
            "agent_idx": 0,
            "cust_msg": "Can I get a refund on my duplicate subscription charge?",
            "agent_msgs": [
                "Thank you for reaching out. Let me verify your account email and invoice reference. Per our Refund Policy, eligible refunds settle within 3 to 5 business days.",
                "Verified and submitted! Happy to help anytime.",
            ],
        },
        {
            "cid": "CUST-4096",
            "cname": "Noah Patel",
            "tier": "standard",
            "channel": "voice",
            "status": "closed",
            "intent": "cancellation",
            "sentiment": "frustrated",
            "days_ago": 4,
            "agent_idx": 1,
            "cust_msg": "Cancel my subscription immediately and refund everything!",
            "agent_msgs": [
                "Okay, your subscription cancellation is noted.",
            ],
        },
        {
            "cid": "CUST-4097",
            "cname": "Clara Oswald",
            "tier": "enterprise",
            "channel": "chat",
            "status": "closed",
            "intent": "chargeback_error",
            "sentiment": "neutral",
            "days_ago": 1,
            "agent_idx": 2,
            "cust_msg": "Seeing gateway error ERR-402 on invoice 9912.",
            "agent_msgs": [
                "Thank you for flagging error ERR-402. Let me verify invoice #9912 and escalate this settlement hold to Tier-2 billing operations per our policy.",
                "Escalation ticket is open with Tier-2 billing operations.",
            ],
        },
        {
            "cid": "CUST-4098",
            "cname": "Ethan Hunt",
            "tier": "premium",
            "channel": "chat",
            "status": "closed",
            "intent": "sla_credit",
            "sentiment": "positive",
            "days_ago": 2,
            "agent_idx": 3,
            "cust_msg": "Thanks for confirming our SLA credit eligibility within 30 days!",
            "agent_msgs": [
                "You are very welcome! Let me confirm your account reference and finalize the 10% service credit per our 30 days SLA policy.",
                "All set—thank you for partnering with us!",
            ],
        },
    ]

    for sc in scenarios:
        agent = sample_agents[int(sc["agent_idx"]) % len(sample_agents)]
        days_ago = int(sc["days_ago"])
        started = now - timedelta(days=days_ago, minutes=22)
        ended = (
            now - timedelta(days=days_ago, minutes=5)
            if sc["status"] == "closed"
            else None
        )
        conv = Conversation(
            customer_id=str(sc["cid"]),
            customer_name=str(sc["cname"]),
            customer_tier=str(sc["tier"]),
            agent_id=agent.id,
            channel=str(sc["channel"]),
            status=str(sc["status"]),
            detected_intent=str(sc["intent"]),
            overall_sentiment=str(sc["sentiment"]),
            escalation_risk=0.78 if sc["sentiment"] in ("angry", "frustrated") else 0.16,
            started_at=started,
            ended_at=ended,
        )
        db.add(conv)
        db.flush()

        db.add(
            Message(
                conversation_id=conv.id,
                sender="customer",
                text_redacted=str(sc["cust_msg"]),
                intent=str(sc["intent"]),
                sentiment=str(sc["sentiment"]),
                sentiment_score=-0.7 if sc["sentiment"] == "angry" else (-0.35 if sc["sentiment"] == "frustrated" else 0.3),
                timestamp=started + timedelta(seconds=15),
            )
        )
        for idx_m, amsg in enumerate(sc["agent_msgs"], start=1):
            db.add(
                Message(
                    conversation_id=conv.id,
                    sender="agent",
                    text_redacted=str(amsg),
                    intent=str(sc["intent"]),
                    sentiment="neutral",
                    sentiment_score=0.2,
                    timestamp=started + timedelta(seconds=45 * idx_m),
                )
            )
        db.add(
            AgentAction(
                conversation_id=conv.id,
                agent_id=agent.id,
                action_type="conversation_started",
                payload_json={"channel": sc["channel"]},
                created_at=started,
            )
        )
        db.commit()

        if sc["status"] == "closed":
            ev, _, _ = enqueue_qa_evaluation(db=db, conversation_id=conv.id)
            ev.created_at = now - timedelta(days=days_ago)
            if ev.evaluated_at:
                ev.evaluated_at = now - timedelta(days=days_ago)
            db.commit()

    # Seed realistic KnowledgeGap records if empty
    if db.scalars(select(KnowledgeGap)).first() is None:
        db.add_all(
            [
                KnowledgeGap(
                    topic="Custom Crypto Wire Refund Policy",
                    sample_query="How do we process refunds for USDC wire payments?",
                    occurrence_count=4,
                    avg_retrieval_confidence=0.19,
                    status="open",
                ),
                KnowledgeGap(
                    topic="EU VAT Reverse Charge Invoice Correction",
                    sample_query="Customer wants retroactive EU VAT ID added to closed invoice",
                    occurrence_count=3,
                    avg_retrieval_confidence=0.24,
                    status="open",
                ),
            ]
        )
        db.commit()

    return {
        "seeded": True,
        "message": "Seeded 2 teams, 4 agents, 8 conversations, 3 indexed KB documents, real QA evaluations, and knowledge gaps",
    }
