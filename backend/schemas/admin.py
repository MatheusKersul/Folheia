from pydantic import BaseModel, Field


class FonteCreateRequest(BaseModel):
    nome: str = Field(min_length=1, max_length=120)
    base_url: str | None = Field(default=None, max_length=500)
    ativo: bool = True
    prioridade: int = Field(default=100, ge=0, le=10000)
    observacoes: str | None = None


class FonteUpdateRequest(BaseModel):
    nome: str | None = Field(default=None, min_length=1, max_length=120)
    base_url: str | None = Field(default=None, max_length=500)
    ativo: bool | None = None
    prioridade: int | None = Field(default=None, ge=0, le=10000)
    observacoes: str | None = None


class FonteResponse(BaseModel):
    id: int
    nome: str
    base_url: str | None = None
    ativo: bool
    prioridade: int
    observacoes: str | None = None


class DenunciaCreateRequest(BaseModel):
    entidade: str = Field(default="edition", max_length=40)
    entidade_id: int = Field(gt=0)
    motivo: str = Field(min_length=3, max_length=80)
    descricao: str | None = Field(default=None, max_length=2000)


class DenunciaResolveRequest(BaseModel):
    status: str = Field(pattern="^(em_analise|resolvido|rejeitado)$")
    decisao: str | None = Field(default=None, max_length=2000)
