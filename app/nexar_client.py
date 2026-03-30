import json

import requests
from urllib3.exceptions import InsecureRequestWarning

GRAPHQL_URL = "https://api.nexar.com/graphql"

GET_LIBRARY_COMPONENTS_QUERY = """
query GetLibraryComponents($workspaceUrl: String!, $first: Int!, $after: String) {
  desLibrary(workspaceUrl: $workspaceUrl) {
    components(first: $first, after: $after) {
      totalCount
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        id
        name
        comment
        description
        folder {
          name
        }
        details {
          parameters {
            type
            name
            value
          }
        }
      }
    }
  }
}
"""


class NexarClient:
    def __init__(self, access_token, verify_tls=False, request_timeout=30):
        self.access_token = access_token
        self.verify_tls = verify_tls
        self.request_timeout = request_timeout

        if not self.verify_tls:
            requests.packages.urllib3.disable_warnings(category=InsecureRequestWarning)

    def run_graphql_query(self, query, variables):
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

        response = requests.post(
            GRAPHQL_URL,
            headers=headers,
            json={"query": query, "variables": variables},
            timeout=self.request_timeout,
            verify=self.verify_tls,
        )
        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            raise RuntimeError(
                f"HTTP {response.status_code} from Nexar GraphQL:\n{response.text}"
            ) from exc

        data = response.json()
        if "errors" in data:
            error_text = json.dumps(data["errors"], indent=2)
            if "AuthExpiredToken" in error_text:
                raise RuntimeError("Your Nexar access token has expired.")
            raise RuntimeError(error_text)
        return data

    def get_library_components_page(self, workspace_url, first=100, after=None):
        result = self.run_graphql_query(
            GET_LIBRARY_COMPONENTS_QUERY,
            {
                "workspaceUrl": workspace_url,
                "first": first,
                "after": after,
            },
        )
        return result["data"]["desLibrary"]["components"]

    def get_all_library_components(self, workspace_url, page_size=100):
        all_components = []
        cursor = None
        total_count = None
        has_next_page = True

        while has_next_page:
            page = self.get_library_components_page(
                workspace_url=workspace_url,
                first=page_size,
                after=cursor,
            )
            all_components.extend(page.get("nodes", []))
            total_count = page.get("totalCount", total_count)

            page_info = page.get("pageInfo", {})
            has_next_page = page_info.get("hasNextPage", False)
            cursor = page_info.get("endCursor")
            if not cursor:
                has_next_page = False

        return {
            "workspaceUrl": workspace_url,
            "pageSize": page_size,
            "fetchedComponentCount": len(all_components),
            "totalCount": total_count,
            "components": all_components,
        }
