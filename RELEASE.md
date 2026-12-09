# Release setup

1. Configure a PyPI Trusted Publisher for project `modpaddock` with:
   - Owner: `Neon727`
   - Repository: `ModPaddock`
   - Workflow: `release.yml`
   - Environment: `pypi`
2. In GitHub, create an environment named `pypi` and add the repository's PyPI trusted publisher.
3. Update `pyproject.toml` to the intended release version before publishing.
4. Publish a GitHub Release. The workflow builds `ModPaddock.exe`, uploads it to the release, and publishes source/wheel packages to PyPI.
