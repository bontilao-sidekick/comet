import os

# Comet refuses to start without these.
os.environ["CONFIGURE_PAGE_PASSWORD"] = "test-configure-password"
os.environ["PUBLIC_API_TOKEN"] = "test-api-token"
