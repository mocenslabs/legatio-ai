"""
Publish / unpublish counterpart agents into the public catalog.

Only organization managers (owner/admin) may change catalog visibility for
agents that belong to their organization. Personal USER_AGENT instances
cannot be listed as negotiation counterparts.
"""

from __future__ import annotations

from typing import Any, cast

from apps.agents.models import Agent
from apps.organizations.models import OrganizationMembership
from apps.organizations.services.membership import (
    OrganizationError,
    OrganizationPermissionError,
)
from core.enums import AgentStatus, AgentType, OrganizationRole


class AgentPublishError(OrganizationError):
    """Invalid publish/unpublish request."""

    default_code = "agent_publish_error"
    default_message = "Cannot change catalog visibility for this agent."
    default_status = 400


def _membership_for_agent(agent: Agent, actor: Any) -> OrganizationMembership:
    if agent.organization_id is None:
        raise AgentPublishError("Only organization-scoped counterpart agents can be published.")
    membership = OrganizationMembership.objects.filter(
        organization_id=agent.organization_id,
        user=actor,
    ).first()
    if membership is None:
        raise OrganizationPermissionError("You are not a member of this agent's organization.")
    if membership.role not in (OrganizationRole.OWNER, OrganizationRole.ADMIN):
        raise OrganizationPermissionError("Only organization owners and admins can publish agents.")
    return membership


def assert_can_publish(agent: Agent, actor: Any) -> OrganizationMembership:
    """Validate actor may change catalog flags for this agent."""
    if agent.deleted_at is not None:
        raise AgentPublishError("Cannot publish a deleted agent.")
    if agent.agent_type not in (AgentType.EXTERNAL_AGENT, AgentType.SIMULATED):
        raise AgentPublishError(
            "Only EXTERNAL_AGENT or SIMULATED counterparts can appear in the catalog."
        )
    if agent.status != AgentStatus.ACTIVE:
        raise AgentPublishError("Only ACTIVE agents can be published.")
    return _membership_for_agent(agent, actor)


def publish_agent(
    *,
    agent: Agent,
    actor: Any,
    category: str | None = None,
) -> Agent:
    """
    Mark agent as listed in GET /agents/catalog/.

    Optionally set/update category (subscription, travel, ...).
    """
    assert_can_publish(agent, actor)
    agent.is_published = True
    update_fields = ["is_published", "updated_at"]
    if category is not None:
        agent.category = category.strip()[:50]
        update_fields.append("category")
    agent.save(update_fields=update_fields)
    return agent


def unpublish_agent(*, agent: Agent, actor: Any) -> Agent:
    """Remove agent from the public catalog."""
    assert_can_publish(agent, actor)
    agent.is_published = False
    agent.save(update_fields=["is_published", "updated_at"])
    return agent


def create_org_counterpart(
    *,
    organization: Any,
    actor: Any,
    name: str,
    description: str = "",
    category: str = "",
    agent_type: str = AgentType.EXTERNAL_AGENT,
    publish: bool = False,
) -> Agent:
    """
    Create an organization-scoped counterpart agent (not a personal USER_AGENT).

    Creator must be owner/admin of the organization.
    """
    membership = OrganizationMembership.objects.filter(
        organization=organization, user=actor
    ).first()
    if membership is None or membership.role not in (
        OrganizationRole.OWNER,
        OrganizationRole.ADMIN,
    ):
        raise OrganizationPermissionError(
            "Only organization owners and admins can create counterpart agents."
        )
    if agent_type not in (AgentType.EXTERNAL_AGENT, AgentType.SIMULATED):
        raise AgentPublishError("Counterpart agents must be EXTERNAL_AGENT or SIMULATED.")

    agent = cast(
        Agent,
        Agent.objects.create(
            owner=None,
            organization=organization,
            agent_type=agent_type,
            name=name.strip()[:100],
            description=(description or "").strip(),
            status=AgentStatus.ACTIVE,
            is_published=False,
            category=(category or "").strip()[:50],
            capabilities=[],
            protocol_version="1.0",
        ),
    )
    if publish:
        return publish_agent(agent=agent, actor=actor, category=category or None)
    return agent
