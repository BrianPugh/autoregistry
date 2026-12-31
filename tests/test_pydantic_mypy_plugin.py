import pytest

mypy_api = pytest.importorskip("mypy.api")
pydantic = pytest.importorskip("pydantic")

SOURCE = """
from typing import Dict

from pydantic import ConfigDict, Field

from autoregistry.pydantic import BaseModel


class Aliased(BaseModel):
    value: int = Field(validation_alias="v")


class Open(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str


class Plain(BaseModel):
    count: int


data: Dict[str, int] = {"count": 1}
Aliased(v=1)
Open(name="a", other=3)
Plain(**data)
Plain()  # type: ignore[call-arg]
"""


def test_pydantic_mypy_plugin_controls_model_constructors(tmp_path):
    """Calls that only pydantic's mypy plugin understands must stay valid.

    If mypy ever applied the metaclass's ``dataclass_transform``, its built-in
    constructor would replace the plugin's and reject these calls.
    """
    source = tmp_path / "models.py"
    program = SOURCE
    if pydantic.VERSION.startswith("2.10."):
        # The mypy plugin gained validation_alias support in Pydantic 2.11.
        program = program.replace("validation_alias=", "alias=")
    source.write_text(program)
    config = tmp_path / "mypy.ini"
    config.write_text("[mypy]\nplugins = pydantic.mypy\nwarn_unused_ignores = True\n")

    stdout, stderr, exit_status = mypy_api.run(
        [
            "--config-file",
            str(config),
            "--cache-dir",
            str(tmp_path / "cache"),
            str(source),
        ]
    )

    assert exit_status == 0, stdout + stderr
