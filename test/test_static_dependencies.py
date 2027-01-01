from build_tools.static_dependencies import clear_dependencies

PYPROJECT = """\
[project]
name = "kolibri"
# the dependencies
dependencies = [
    "django==3.2.25",
    "Cryptography>=40.0.2; platform_machine != 'armv7l'",
    "requests>=2.27.1,<3",
]

[project.optional-dependencies]
redis = ["redis==3.5.3"]
"""


def test_clear_dependencies_empties_only_project_dependencies(tmp_path):
    path = tmp_path / "pyproject.toml"
    path.write_text(PYPROJECT)
    clear_dependencies(str(path))
    assert path.read_text() == PYPROJECT.replace(
        """dependencies = [
    "django==3.2.25",
    "Cryptography>=40.0.2; platform_machine != 'armv7l'",
    "requests>=2.27.1,<3",
]""",
        "dependencies = []",
    )
