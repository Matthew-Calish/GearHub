"""Kontener zależności aplikacji łączący serwisy PostgreSQL, MongoDB i Neo4j."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from app.config import Settings, get_settings
from app.services.integration_service import IntegrationService
from app.services.mongo_service import MongoService, create_mongo_service
from app.services.neo4j_service import Neo4jService, create_neo4j_service
from app.services.outbox_worker import OutboxWorker
from app.services.sql_service import SqlService, create_sql_service


@dataclass
class AppContainer:
    settings: Settings
    neo4j: Neo4jService
    sql: SqlService
    mongo: MongoService
    integration: IntegrationService
    outbox_worker: OutboxWorker

    def close(self) -> None:
        self.neo4j.close()
        self.mongo.close()


def build_container(settings: Settings | None = None) -> AppContainer:
    cfg = settings or get_settings()
    neo4j_svc = create_neo4j_service(cfg)
    sql_svc = create_sql_service(cfg)
    mongo_svc = create_mongo_service(cfg)
    integration_svc = IntegrationService(sql_svc, mongo_svc, neo4j_svc)
    outbox_worker = OutboxWorker(sql_svc, mongo_svc, neo4j_svc)
    return AppContainer(
        settings=cfg,
        neo4j=neo4j_svc,
        sql=sql_svc,
        mongo=mongo_svc,
        integration=integration_svc,
        outbox_worker=outbox_worker,
    )


def get_container(request: Request) -> AppContainer:
    return request.app.state.container
