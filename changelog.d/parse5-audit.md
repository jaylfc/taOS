### Security

- Updated `parse5` to 8.1.1 (and `entities` to 9.0.0, which it needs) in the desktop web build. This fixes a high severity denial of service weakness, GHSA-wp8c-jm64-5g84. Only the test tools (`jsdom`) use `parse5`, so installed copies of taOS were not affected.
