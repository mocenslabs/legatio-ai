"""Tests for the published agent catalog endpoint."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient

from apps.agents.models import Agent
from core.enums import AgentStatus, AgentType

User = get_user_model()


@pytest.mark.django_db
class TestAgentCatalog:
    def setup_method(self) -> None:
        self.user = User.objects.create_user(
            email="catalog@example.com",
            password="testpass123",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

        self.published = Agent.objects.create(
            owner=None,
            agent_type=AgentType.SIMULATED,
            name="Published ISP",
            description="In catalog",
            status=AgentStatus.ACTIVE,
            is_published=True,
            category="subscription",
        )
        self.draft = Agent.objects.create(
            owner=None,
            agent_type=AgentType.SIMULATED,
            name="Draft Vendor",
            description="Not in catalog",
            status=AgentStatus.ACTIVE,
            is_published=False,
            category="commerce",
        )
        self.mine = Agent.objects.create(
            owner=self.user,
            agent_type=AgentType.USER_AGENT,
            name="My Agent",
            status=AgentStatus.ACTIVE,
            is_published=False,
        )

    def test_catalog_lists_only_published(self) -> None:
        response = self.client.get("/api/v1/agents/catalog/")
        assert response.status_code == status.HTTP_200_OK
        names = {row["name"] for row in response.data}
        assert "Published ISP" in names
        assert "Draft Vendor" not in names
        assert "My Agent" not in names

    def test_catalog_filter_by_category(self) -> None:
        Agent.objects.create(
            owner=None,
            agent_type=AgentType.SIMULATED,
            name="Published Hotel",
            status=AgentStatus.ACTIVE,
            is_published=True,
            category="travel",
        )
        response = self.client.get("/api/v1/agents/catalog/", {"category": "travel"})
        assert response.status_code == status.HTTP_200_OK
        names = {row["name"] for row in response.data}
        assert "Published Hotel" in names
        assert "Published ISP" not in names

    def test_catalog_requires_auth(self) -> None:
        client = APIClient()
        response = client.get("/api/v1/agents/catalog/")
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )
