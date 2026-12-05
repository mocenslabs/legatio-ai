"""Unit tests for agent catalog publish/unpublish service."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.agents.models import Agent
from apps.agents.services.publish import (
    AgentPublishError,
    create_org_counterpart,
    publish_agent,
    unpublish_agent,
)
from apps.organizations.models import Organization, OrganizationMembership
from apps.organizations.services.membership import OrganizationPermissionError
from core.enums import AgentStatus, AgentType, OrganizationRole, OrganizationStatus

User = get_user_model()


@pytest.fixture
def owner(db: None) -> object:
    return User.objects.create_user(email="owner@example.com", password="x")


@pytest.fixture
def admin(db: None) -> object:
    return User.objects.create_user(email="admin@example.com", password="x")


@pytest.fixture
def member(db: None) -> object:
    return User.objects.create_user(email="member@example.com", password="x")


@pytest.fixture
def outsider(db: None) -> object:
    return User.objects.create_user(email="out@example.com", password="x")


@pytest.fixture
def org(owner: object, admin: object, member: object) -> Organization:
    organization = Organization.objects.create(
        name="Acme ISP",
        slug="acme-isp",
        status=OrganizationStatus.ACTIVE,
        created_by=owner,
    )
    OrganizationMembership.objects.create(
        organization=organization, user=owner, role=OrganizationRole.OWNER
    )
    OrganizationMembership.objects.create(
        organization=organization, user=admin, role=OrganizationRole.ADMIN
    )
    OrganizationMembership.objects.create(
        organization=organization, user=member, role=OrganizationRole.MEMBER
    )
    return organization


@pytest.fixture
def counterpart(org: Organization) -> Agent:
    return Agent.objects.create(
        owner=None,
        organization=org,
        agent_type=AgentType.EXTERNAL_AGENT,
        name="Acme Broadband",
        status=AgentStatus.ACTIVE,
        is_published=False,
        category="",
    )


@pytest.mark.django_db
class TestPublishService:
    def test_owner_can_publish_and_unpublish(
        self, counterpart: Agent, owner: object
    ) -> None:
        agent = publish_agent(agent=counterpart, actor=owner, category="subscription")
        assert agent.is_published is True
        assert agent.category == "subscription"
        agent = unpublish_agent(agent=agent, actor=owner)
        assert agent.is_published is False

    def test_admin_can_publish(self, counterpart: Agent, admin: object) -> None:
        agent = publish_agent(agent=counterpart, actor=admin, category="subscription")
        assert agent.is_published is True

    def test_member_cannot_publish(self, counterpart: Agent, member: object) -> None:
        with pytest.raises(OrganizationPermissionError):
            publish_agent(agent=counterpart, actor=member)

    def test_outsider_cannot_publish(self, counterpart: Agent, outsider: object) -> None:
        with pytest.raises(OrganizationPermissionError):
            publish_agent(agent=counterpart, actor=outsider)

    def test_user_agent_cannot_publish(self, org: Organization, owner: object) -> None:
        personal = Agent.objects.create(
            owner=owner,
            organization=org,
            agent_type=AgentType.USER_AGENT,
            name="My Bot",
            status=AgentStatus.ACTIVE,
        )
        with pytest.raises(AgentPublishError):
            publish_agent(agent=personal, actor=owner)

    def test_no_organization_cannot_publish(self, owner: object) -> None:
        seed_like = Agent.objects.create(
            owner=None,
            organization=None,
            agent_type=AgentType.SIMULATED,
            name="Lonely Sim",
            status=AgentStatus.ACTIVE,
        )
        with pytest.raises(AgentPublishError):
            publish_agent(agent=seed_like, actor=owner)

    def test_suspended_cannot_publish(self, counterpart: Agent, owner: object) -> None:
        counterpart.status = AgentStatus.SUSPENDED
        counterpart.save(update_fields=["status"])
        with pytest.raises(AgentPublishError):
            publish_agent(agent=counterpart, actor=owner)

    def test_deleted_cannot_publish(self, counterpart: Agent, owner: object) -> None:
        counterpart.deleted_at = timezone.now()
        counterpart.save(update_fields=["deleted_at"])
        with pytest.raises(AgentPublishError):
            publish_agent(agent=counterpart, actor=owner)

    def test_create_org_counterpart_and_publish(
        self, org: Organization, owner: object
    ) -> None:
        agent = create_org_counterpart(
            organization=org,
            actor=owner,
            name="Acme Fibre",
            description="Demo",
            category="subscription",
            publish=True,
        )
        assert agent.organization_id == org.id
        assert agent.owner_id is None
        assert agent.is_published is True
        assert agent.category == "subscription"
        assert agent.agent_type == AgentType.EXTERNAL_AGENT

    def test_create_org_counterpart_without_publish(
        self, org: Organization, owner: object
    ) -> None:
        agent = create_org_counterpart(
            organization=org,
            actor=owner,
            name="Draft Fibre",
            publish=False,
        )
        assert agent.is_published is False

    def test_create_org_counterpart_member_forbidden(
        self, org: Organization, member: object
    ) -> None:
        with pytest.raises(OrganizationPermissionError):
            create_org_counterpart(
                organization=org,
                actor=member,
                name="Nope",
            )

    def test_create_org_counterpart_rejects_user_agent_type(
        self, org: Organization, owner: object
    ) -> None:
        with pytest.raises(AgentPublishError):
            create_org_counterpart(
                organization=org,
                actor=owner,
                name="Bad Type",
                agent_type=AgentType.USER_AGENT,
            )
