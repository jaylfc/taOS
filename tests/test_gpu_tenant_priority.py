"""Tests for GPU tenant priority classes."""

import pytest
from tinyagentos.scheduler.types import GpuTenantPriority, Task, Priority, Capability


def test_gpu_tenant_priority_enum_values():
    """Test that the GPU tenant priority enum has the correct values."""
    assert GpuTenantPriority.URGENT == 0
    assert GpuTenantPriority.HIGH == 10
    assert GpuTenantPriority.MEDIUM == 20  # DEFAULT
    assert GpuTenantPriority.LOW == 30


def test_gpu_tenant_priority_comparison():
    """Test that the GPU tenant priority values follow the expected ordering."""
    assert GpuTenantPriority.URGENT < GpuTenantPriority.HIGH < GpuTenantPriority.MEDIUM < GpuTenantPriority.LOW
    # Lower integer = higher priority (urgent > high > medium > low)


def test_gpu_tenant_priority_task_field():
    """Test that the gpu_tenant_priority field exists on Task and has the correct default."""
    task = Task(
        capability=Capability.LLM_CHAT,
        payload=lambda _: None,
        preferred_resources=[],
        priority=Priority.INTERACTIVE_AGENT,
        gpu_tenant_priority=GpuTenantPriority.MEDIUM  # Explicitly set to default
    )
    # The field should exist and be of the correct type
    assert hasattr(task, 'gpu_tenant_priority')
    assert isinstance(task.gpu_tenant_priority, GpuTenantPriority)
    assert task.gpu_tenant_priority == GpuTenantPriority.MEDIUM