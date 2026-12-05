"""
Views for the agents app.

Exposes Agent list/retrieve/create/update/soft-delete with ownership isolation.
Authenticated users may list:
  - their own agents (owner=user)
  - external/simulated agents (owner is null) for negotiation pairing

Catalog:
  GET  /api/v1/agents/catalog/
  POST /api/v1/agents/{id}/publish/
  POST /api/v1/agents/{id}/unpublish/
  POST /api/v1/agents/org-counterparts/
"""

from typing import Any
from uuid import UUID

from django.db.models import Q, QuerySet
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from apps.agents.models import Agent
from apps.agents.serializers import (
    AgentCreateSerializer,
    AgentSerializer,
    AgentUpdateSerializer,
    OrgCounterpartCreateSerializer,
    PublishAgentSerializer,
)
from apps.agents.services.publish import (
    AgentPublishError,
    create_org_counterpart,
    publish_agent,
    unpublish_agent,
)
from apps.organizations.models import Organization
from apps.organizations.services.membership import OrganizationPermissionError
from core.enums import AgentStatus, AgentType


class AgentViewSet(ModelViewSet):  # type: ignore[type-arg]
    """ViewSet for Agent."""

    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    ordering = ["-created_at"]

    def get_queryset(self) -> QuerySet[Agent]:
        user = self.request.user
        if not user or not user.is_authenticated:
            return Agent.objects.none()

        # Own agents + shared external/simulated (no personal owner)
        return Agent.objects.filter(
            Q(owner=user)
            | Q(
                owner__isnull=True,
                agent_type__in=[
                    AgentType.EXTERNAL_AGENT,
                    AgentType.SIMULATED,
                ],
            )
        ).order_by("-created_at")

    def get_serializer_class(self) -> Any:
        if self.action == "create":
            return AgentCreateSerializer
        if self.action in ("partial_update", "update"):
            return AgentUpdateSerializer
        if self.action == "publish":
            return PublishAgentSerializer
        if self.action == "create_org_counterpart":
            return OrgCounterpartCreateSerializer
        return AgentSerializer

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        agent = serializer.save()
        return Response(
            AgentSerializer(agent, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        agent = self.get_object()
        if agent.owner_id != request.user.id:
            return Response(
                {"error": "You can only update your own agents."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if agent.agent_type != AgentType.USER_AGENT:
            return Response(
                {"error": "Only USER_AGENT instances can be updated via API."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = self.get_serializer(agent, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(AgentSerializer(agent, context={"request": request}).data)

    def destroy(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        agent = self.get_object()
        if agent.owner_id != request.user.id:
            return Response(
                {"error": "You can only delete your own agents."},
                status=status.HTTP_403_FORBIDDEN,
            )
        agent.soft_delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"], url_path="catalog")
    def catalog(self, request: Request) -> Response:
        """List published counterparts available for negotiation."""
        qs = Agent.objects.filter(
            is_published=True,
            status=AgentStatus.ACTIVE,
            agent_type__in=[AgentType.EXTERNAL_AGENT, AgentType.SIMULATED],
            deleted_at__isnull=True,
        ).order_by("category", "name")

        category = request.query_params.get("category")
        if category:
            qs = qs.filter(category__iexact=category.strip())

        serializer = AgentSerializer(qs, many=True, context={"request": request})
        return Response(serializer.data)

    @action(detail=True, methods=["post"], url_path="publish")
    def publish(self, request: Request, pk: UUID | None = None) -> Response:
        """Publish an org-scoped counterpart into the catalog."""
        agent = self.get_object()
        ser = PublishAgentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        category = ser.validated_data.get("category")
        try:
            agent = publish_agent(
                agent=agent,
                actor=request.user,
                category=category if category is not None else None,
            )
        except OrganizationPermissionError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except AgentPublishError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(AgentSerializer(agent, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="unpublish")
    def unpublish(self, request: Request, pk: UUID | None = None) -> Response:
        """Remove an org-scoped counterpart from the catalog."""
        agent = self.get_object()
        try:
            agent = unpublish_agent(agent=agent, actor=request.user)
        except OrganizationPermissionError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except AgentPublishError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(AgentSerializer(agent, context={"request": request}).data)

    @action(detail=False, methods=["post"], url_path="org-counterparts")
    def create_org_counterpart(self, request: Request) -> Response:
        """Create a counterpart agent under an organization (owner/admin)."""
        ser = OrgCounterpartCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        try:
            org = Organization.objects.get(pk=data["organization_id"])
        except Organization.DoesNotExist:
            return Response(
                {"error": "Organization not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            agent = create_org_counterpart(
                organization=org,
                actor=request.user,
                name=data["name"],
                description=data.get("description") or "",
                category=data.get("category") or "",
                publish=bool(data.get("publish")),
            )
        except OrganizationPermissionError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except AgentPublishError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            AgentSerializer(agent, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )
