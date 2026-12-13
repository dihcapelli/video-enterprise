"""Repositórios por agregado."""
from __future__ import annotations

from sqlalchemy import func, select

from .. import models as m
from .base import Repository


class DirectorRepo(Repository[m.Director]):
    model = m.Director


class XpRepo(Repository[m.XpEvent]):
    model = m.XpEvent

    def total_for(self, director_id: int) -> int:
        stmt = select(func.coalesce(func.sum(m.XpEvent.amount), 0)).where(
            m.XpEvent.director_id == director_id
        )
        return int(self.session.scalar(stmt) or 0)

    def recent(self, director_id: int, limit: int = 10) -> list[m.XpEvent]:
        stmt = (
            select(m.XpEvent)
            .where(m.XpEvent.director_id == director_id)
            .order_by(m.XpEvent.created_at.desc(), m.XpEvent.id.desc())
            .limit(limit)
        )
        return list(self.session.scalars(stmt))


class CollaboratorRepo(Repository[m.ChannelCollaborator]):
    model = m.ChannelCollaborator

    def by_channel(self) -> dict[int, list[int]]:
        out: dict[int, list[int]] = {}
        for r in self.list(order_by=m.ChannelCollaborator.created_at):
            out.setdefault(r.channel_id, []).append(r.director_id)
        return out

    def of_channel(self, channel_id: int) -> list[int]:
        return [r.director_id for r in self.list(m.ChannelCollaborator.channel_id == channel_id,
                                                 order_by=m.ChannelCollaborator.created_at)]


class PipelineRepo(Repository[m.Pipeline]):
    model = m.Pipeline

    def default(self) -> m.Pipeline | None:
        return self.first(m.Pipeline.is_default.is_(True))


class StageRepo(Repository[m.PipelineStage]):
    model = m.PipelineStage


class ChannelRepo(Repository[m.Channel]):
    model = m.Channel


class PlatformRepo(Repository[m.ChannelPlatform]):
    model = m.ChannelPlatform


class AgentRepo(Repository[m.Agent]):
    model = m.Agent


class AgentRunRepo(Repository[m.AgentRun]):
    model = m.AgentRun


class ItemRepo(Repository[m.ProductionItem]):
    model = m.ProductionItem


class ItemCommentRepo(Repository[m.ItemComment]):
    model = m.ItemComment


class ItemHistoryRepo(Repository[m.ItemHistory]):
    model = m.ItemHistory


class StageOutputRepo(Repository[m.StageOutput]):
    model = m.StageOutput


class VideoMetricRepo(Repository[m.VideoMetric]):
    model = m.VideoMetric


class ChannelPerformanceRepo(Repository[m.ChannelPerformance]):
    model = m.ChannelPerformance


class OutlierRepo(Repository[m.Outlier]):
    model = m.Outlier


class IdeaRepo(Repository[m.Idea]):
    model = m.Idea


class InsightRepo(Repository[m.Insight]):
    model = m.Insight


class RadarSearchRepo(Repository[m.RadarSearch]):
    model = m.RadarSearch


class RadarChannelRepo(Repository[m.RadarChannel]):
    model = m.RadarChannel


class RadarVideoRepo(Repository[m.RadarVideo]):
    model = m.RadarVideo


class RadarSnapshotRepo(Repository[m.RadarSnapshot]):
    model = m.RadarSnapshot


class RadarCallRepo(Repository[m.RadarCall]):
    model = m.RadarCall


class RadarNicheRepo(Repository[m.RadarNiche]):
    model = m.RadarNiche


class TaskRepo(Repository[m.Task]):
    model = m.Task


class FinanceRepo(Repository[m.FinanceEntry]):
    model = m.FinanceEntry


class NoteRepo(Repository[m.Note]):
    model = m.Note


class MetricRepo(Repository[m.MetricDefinition]):
    model = m.MetricDefinition


class SnapshotRepo(Repository[m.Snapshot]):
    model = m.Snapshot


class SettingRepo(Repository[m.AppSetting]):
    model = m.AppSetting


__all__ = [
    "IntegrationKeyRepo",
    "AgentRepo",
    "AgentRunRepo",
    "ChannelPerformanceRepo",
    "ChannelRepo",
    "DirectorRepo",
    "FinanceRepo",
    "ItemCommentRepo",
    "ItemHistoryRepo",
    "ItemRepo",
    "MetricRepo",
    "NoteRepo",
    "StageOutputRepo",
    "VideoMetricRepo",
    "PipelineRepo",
    "PlatformRepo",
    "Repository",
    "SettingRepo",
    "SnapshotRepo",
    "StageRepo",
    "TaskRepo",
    "XpRepo",
]


class NotificationRepo(Repository[m.Notification]):
    model = m.Notification


class NotificationPrefRepo(Repository[m.NotificationPref]):
    model = m.NotificationPref


class PushSubscriptionRepo(Repository[m.PushSubscription]):
    model = m.PushSubscription


class IntegrationKeyRepo(Repository[m.IntegrationKey]):
    model = m.IntegrationKey

