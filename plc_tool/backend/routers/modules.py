from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import FBModule, FBSignalTemplate, GVLBlock, Signal

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]


class ModuleCreate(BaseModel):
    name: str = Field(max_length=128)
    description: str = Field(default="", max_length=512)
    category: str = Field(default="", max_length=128)

    @field_validator("name")
    @classmethod
    def name_must_start_with_fb(cls, value: str) -> str:
        if not value.startswith("FB_"):
            raise ValueError("module name must start with FB_")
        return value


class ModuleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=128)
    description: Optional[str] = Field(default=None, max_length=512)
    category: Optional[str] = Field(default=None, max_length=128)

    @field_validator("name")
    @classmethod
    def name_must_start_with_fb(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not value.startswith("FB_"):
            raise ValueError("module name must start with FB_")
        return value


class SignalTemplateCreate(BaseModel):
    name_suffix: str = Field(max_length=128)
    plc_data_type: str = Field(max_length=64)
    signal_type: str = Field(max_length=32)
    analog_signal_type: str = Field(default="", max_length=64)
    normal_state: str = Field(default="", max_length=16)
    engineering_unit: str = Field(default="", max_length=64)
    notes: str = Field(default="", max_length=2000)
    sort_order: int = 0


class SignalTemplateUpdate(BaseModel):
    name_suffix: Optional[str] = Field(default=None, max_length=128)
    plc_data_type: Optional[str] = Field(default=None, max_length=64)
    signal_type: Optional[str] = Field(default=None, max_length=32)
    analog_signal_type: Optional[str] = Field(default=None, max_length=64)
    normal_state: Optional[str] = Field(default=None, max_length=16)
    engineering_unit: Optional[str] = Field(default=None, max_length=64)
    notes: Optional[str] = Field(default=None, max_length=2000)
    sort_order: Optional[int] = None


class SignalTemplateOut(BaseModel):
    id: int
    module_id: int
    name_suffix: str
    plc_data_type: str
    signal_type: str
    analog_signal_type: str
    normal_state: str
    engineering_unit: str
    notes: str
    sort_order: int


class ModuleOut(BaseModel):
    id: int
    name: str
    description: str
    category: str
    usage_count: int
    signal_count: int


class ModuleDetail(ModuleOut):
    signal_templates: list[SignalTemplateOut]


class InstantiateBody(BaseModel):
    gvl_block_id: int
    prefix: str = Field(max_length=128)


class FromGVLBody(BaseModel):
    gvl_block_id: int
    signal_ids: list[int]
    module_name: str = Field(max_length=128)

    @field_validator("module_name")
    @classmethod
    def name_must_start_with_fb(cls, value: str) -> str:
        if not value.startswith("FB_"):
            raise ValueError("module name must start with FB_")
        return value


def _module_to_out(module: FBModule, session: Session) -> ModuleOut:
    signal_count = len(session.exec(
        select(FBSignalTemplate).where(FBSignalTemplate.module_id == module.id)
    ).all())
    return ModuleOut(
        id=module.id,  # type: ignore[arg-type]
        name=module.name,
        description=module.description,
        category=module.category,
        usage_count=module.usage_count,
        signal_count=signal_count,
    )


def _template_to_out(template: FBSignalTemplate) -> SignalTemplateOut:
    return SignalTemplateOut(
        id=template.id,  # type: ignore[arg-type]
        module_id=template.module_id,
        name_suffix=template.name_suffix,
        plc_data_type=template.plc_data_type,
        signal_type=template.signal_type,
        analog_signal_type=template.analog_signal_type,
        normal_state=template.normal_state,
        engineering_unit=template.engineering_unit,
        notes=template.notes,
        sort_order=template.sort_order,
    )


def _module_detail(module: FBModule, session: Session) -> ModuleDetail:
    templates = session.exec(
        select(FBSignalTemplate)
        .where(FBSignalTemplate.module_id == module.id)
        .order_by(FBSignalTemplate.sort_order, FBSignalTemplate.id)
    ).all()
    return ModuleDetail(
        **_module_to_out(module, session).model_dump(),
        signal_templates=[_template_to_out(template) for template in templates],
    )


def _get_module_or_404(module_id: int, session: Session) -> FBModule:
    module = session.get(FBModule, module_id)
    if not module:
        raise HTTPException(status_code=404, detail=f"Module {module_id} not found")
    return module


def _get_template_or_404(template_id: int, session: Session) -> FBSignalTemplate:
    template = session.get(FBSignalTemplate, template_id)
    if not template:
        raise HTTPException(status_code=404, detail=f"Signal template {template_id} not found")
    return template


def _get_gvl_block_or_404(gvl_block_id: int, session: Session) -> GVLBlock:
    block = session.get(GVLBlock, gvl_block_id)
    if not block:
        raise HTTPException(status_code=404, detail=f"GVL block {gvl_block_id} not found")
    return block


def _common_prefix_ending_with_underscore(names: list[str]) -> str:
    if not names:
        return ""

    prefix = names[0]
    for name in names[1:]:
        while not name.startswith(prefix) and prefix:
            prefix = prefix[:-1]

    underscore_index = prefix.rfind("_")
    if underscore_index == -1:
        return ""
    return prefix[:underscore_index + 1]


@router.get("", response_model=list[ModuleOut], include_in_schema=False)
@router.get("/", response_model=list[ModuleOut])
def list_modules(session: SessionDep):
    modules = session.exec(select(FBModule).order_by(FBModule.name)).all()
    return [_module_to_out(module, session) for module in modules]


@router.post("", response_model=ModuleOut, status_code=201, include_in_schema=False)
@router.post("/", response_model=ModuleOut, status_code=201)
def create_module(body: ModuleCreate, session: SessionDep):
    module = FBModule(**body.model_dump())
    session.add(module)
    session.commit()
    session.refresh(module)
    return _module_to_out(module, session)


@router.get("/{module_id}", response_model=ModuleDetail)
def get_module(module_id: int, session: SessionDep):
    return _module_detail(_get_module_or_404(module_id, session), session)


@router.put("/{module_id}", response_model=ModuleOut)
def update_module(module_id: int, body: ModuleUpdate, session: SessionDep):
    module = _get_module_or_404(module_id, session)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(module, field, value)
    session.add(module)
    session.commit()
    session.refresh(module)
    return _module_to_out(module, session)


@router.delete("/{module_id}", status_code=204)
def delete_module(module_id: int, session: SessionDep):
    module = _get_module_or_404(module_id, session)
    templates = session.exec(
        select(FBSignalTemplate).where(FBSignalTemplate.module_id == module_id)
    ).all()
    for template in templates:
        session.delete(template)
    session.delete(module)
    session.commit()


@router.post("/{module_id}/signals", response_model=SignalTemplateOut, status_code=201)
def add_signal_template(module_id: int, body: SignalTemplateCreate, session: SessionDep):
    _get_module_or_404(module_id, session)
    template = FBSignalTemplate(module_id=module_id, **body.model_dump())
    session.add(template)
    session.commit()
    session.refresh(template)
    return _template_to_out(template)


@router.put("/signals/{template_id}", response_model=SignalTemplateOut)
def update_signal_template(template_id: int, body: SignalTemplateUpdate, session: SessionDep):
    template = _get_template_or_404(template_id, session)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(template, field, value)
    session.add(template)
    session.commit()
    session.refresh(template)
    return _template_to_out(template)


@router.delete("/signals/{template_id}", status_code=204)
def delete_signal_template(template_id: int, session: SessionDep):
    template = _get_template_or_404(template_id, session)
    session.delete(template)
    session.commit()


@router.post("/{module_id}/instantiate", response_model=list[int], status_code=201)
def instantiate_module(module_id: int, body: InstantiateBody, session: SessionDep):
    module = _get_module_or_404(module_id, session)
    _get_gvl_block_or_404(body.gvl_block_id, session)
    templates = session.exec(
        select(FBSignalTemplate)
        .where(FBSignalTemplate.module_id == module.id)
        .order_by(FBSignalTemplate.sort_order, FBSignalTemplate.id)
    ).all()

    created: list[Signal] = []
    try:
        for template in templates:
            signal = Signal(
                gvl_block_id=body.gvl_block_id,
                name=f"{body.prefix}_{template.name_suffix}",
                plc_data_type=template.plc_data_type,
                signal_type=template.signal_type,
                analog_signal_type=template.analog_signal_type,
                normal_state=template.normal_state,
                engineering_unit=template.engineering_unit,
                notes=template.notes,
                sort_order=template.sort_order,
            )
            session.add(signal)
            created.append(signal)
        module.usage_count += 1
        session.add(module)
        session.commit()
        for signal in created:
            session.refresh(signal)
        return [signal.id for signal in created if signal.id is not None]
    except Exception:
        session.rollback()
        raise


@router.post("/from-gvl", response_model=ModuleDetail, status_code=201)
def create_module_from_gvl(body: FromGVLBody, session: SessionDep):
    _get_gvl_block_or_404(body.gvl_block_id, session)
    if not body.signal_ids:
        raise HTTPException(status_code=422, detail="signal_ids must not be empty")

    signals: list[Signal] = []
    for signal_id in body.signal_ids:
        signal = session.get(Signal, signal_id)
        if not signal or signal.gvl_block_id != body.gvl_block_id:
            raise HTTPException(status_code=404, detail=f"Signal {signal_id} not found in GVL block")
        signals.append(signal)

    prefix = _common_prefix_ending_with_underscore([signal.name for signal in signals])
    module = FBModule(name=body.module_name)

    try:
        session.add(module)
        session.flush()
        for signal in signals:
            template = FBSignalTemplate(
                module_id=module.id,  # type: ignore[arg-type]
                name_suffix=signal.name[len(prefix):],
                plc_data_type=signal.plc_data_type,
                signal_type=signal.signal_type,
                analog_signal_type=signal.analog_signal_type,
                normal_state=signal.normal_state,
                engineering_unit=signal.engineering_unit,
                notes=signal.notes,
                sort_order=signal.sort_order,
            )
            session.add(template)
        session.commit()
        session.refresh(module)
        return _module_detail(module, session)
    except Exception:
        session.rollback()
        raise
