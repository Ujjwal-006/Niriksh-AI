from pydantic import BaseModel


class DatabaseHealth(BaseModel):
    connected: bool
    dialect: str
    detail: str


class RedisHealth(BaseModel):
    connected: bool
    detail: str


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str
    database: DatabaseHealth
    redis: RedisHealth
