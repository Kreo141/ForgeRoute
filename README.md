# ForgeRoute

**ForgeRoute** is a command-line tool that generates CRUD routes directly from your [Pydantic](https://docs.pydantic.dev/) models.

## Installation

```bash
pip install forgeroute
```

## Usage

```bash
# Check version and help
forgeroute --version
forgeroute --help

# Generate CRUD routes from a Pydantic model
forgeroute generate path/to/models.py --model User --output routes/user.py
```

## Local Development

```bash
# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install in editable mode with dev dependencies
pip install -e ".[dev]"

# Run tests and linters
pytest
ruff check .
mypy src
```

## Building & Publishing to PyPI

```bash
python3 -m build
twine check dist/*
twine upload dist/*
```

## License

Released under the [MIT License](LICENSE).
