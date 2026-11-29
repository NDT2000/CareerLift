"""Manage personal workspaces in the local database."""

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.engine import Engine

workspaces = sa.Table(
    "workspaces",
    sa.MetaData(),
    sa.Column("id", sa.Integer, primary_key=True),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("description", sa.Text, nullable=False, server_default=""),
)


class WorkspaceInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


def list_workspaces(engine: Engine) -> list[dict]:
    with engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                sa.select(workspaces).order_by(workspaces.c.id.desc())
            ).mappings()
        ]


def create_workspace(engine: Engine, workspace: WorkspaceInput) -> dict:
    fields = workspace.model_dump()
    with engine.begin() as connection:
        result = connection.execute(workspaces.insert().values(**fields))
        return {"id": result.inserted_primary_key[0], **fields}
