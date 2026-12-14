# Release checklist

1. Review the source and fixtures. Include only synthetic examples, not real market data, credentials, or service configuration.
2. Run `python3 -m unittest discover -s tests -v` from a fresh checkout and verify the documented CLI examples.
3. Update the changelog and version. Verify the MIT license and link to the reviewed commit when publishing a release.
