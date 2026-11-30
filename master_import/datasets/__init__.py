"""The datasets that can be imported. Add one here to put it on the page."""

from django.apps import apps

from .assigned_leave import AssignedLeaveDataset
from .employees import EmployeesDataset

DATASETS = {"employees": EmployeesDataset()}

# Recruitment and Asset are optional apps: their datasets import those apps'
# models, so they are only offered while the app is installed.
if apps.is_installed("recruitment"):
    from .candidates import CandidatesDataset

    DATASETS["candidates"] = CandidatesDataset()

DATASETS["assigned_leave"] = AssignedLeaveDataset()

if apps.is_installed("asset"):
    from .asset_allocation import AssetAllocationDataset
    from .assets import AssetsDataset

    DATASETS["assets"] = AssetsDataset()
    DATASETS["asset_allocation"] = AssetAllocationDataset()


def get_dataset(key):
    return DATASETS.get(key)


def default_dataset():
    return next(d for d in DATASETS.values() if d.available)
