# Functional tests

Written before the demo app was hardened. These are the behavior contracts.

1. **GET / returns 200 and a welcome page.** Request `/` and expect HTTP 200 with HTML that includes a welcome heading.
2. **GET /search returns 200.** Request `/search?q=hello` and expect HTTP 200.
3. **Unknown paths return 404.** Request `/missing` and expect HTTP 404.
