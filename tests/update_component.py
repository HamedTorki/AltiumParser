import json

import requests
from requests.exceptions import SSLError

# ==============================
# CONFIGURATION
# ==============================
# Paste your token here. It must have design scope and permission to edit the workspace.
ACCESS_TOKEN = "PASTE_ACCESS_TOKEN_HERE"

# Workspace and target component.
WORKSPACE_URL = "https://karl-storz-se-co-kg.365.altium.com/"

# Preferred: paste the exact component revision ID here.
COMPONENT_ID = "PASTE_COMPONENT_ID_HERE"

# Optional fallback if you do not know the component ID yet.
# The script will fetch components and pick the first exact name match.
COMPONENT_NAME = "CMP-00032-00008-2"

# Update behavior.
RELEASE_NOTE = "Update component parameters from API"
REPLACE_EXISTING = False
VERIFY_TLS = False
REQUEST_TIMEOUT = 30
FETCH_COUNT = 100

# Parameters to write.
# If REPLACE_EXISTING is False:
# - existing parameter names will be updated
# - new parameter names will be added
# If REPLACE_EXISTING is True:
# - all existing parameters are replaced with only the items below
PARAMETERS = [
    {"name": "Test", "value": "abc"},
    {"name": "Test2", "value": "123"},
]

GRAPHQL_URL = "https://api.nexar.com/graphql"


def run_graphql_query(query, variables):
    headers = {
        "Authorization": f"Bearer {ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }

    response = requests.post(
        GRAPHQL_URL,
        headers=headers,
        json={"query": query, "variables": variables},
        timeout=REQUEST_TIMEOUT,
        verify=VERIFY_TLS,
    )

    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        raise RuntimeError(
            f"HTTP {response.status_code} from Nexar GraphQL:\n{response.text}"
        ) from exc

    data = response.json()
    if "errors" in data:
        raise RuntimeError(json.dumps(data["errors"], indent=2))
    return data


def find_component_id_by_name(workspace_url, component_name):
    query = """
    query FindComponentByName($workspaceUrl: String!, $first: Int!) {
      desLibrary(workspaceUrl: $workspaceUrl) {
        components(first: $first) {
          totalCount
          pageInfo {
            hasNextPage
            endCursor
          }
          nodes {
            id
            name
            description
          }
        }
      }
    }
    """

    result = run_graphql_query(
        query,
        {"workspaceUrl": workspace_url, "first": FETCH_COUNT},
    )
    components = result["data"]["desLibrary"]["components"]["nodes"]

    for component in components:
        if component.get("name") == component_name:
            return component["id"]

    raise RuntimeError(
        f"Component named '{component_name}' was not found in the first {FETCH_COUNT} library components."
    )


def update_component_parameters(component_id, release_note, parameters, replace_existing):
    query = """
    mutation UpdateComponentParams(
      $componentId: ID!,
      $releaseNote: String!,
      $replaceExisting: Boolean!,
      $parameters: [DesComponentParameterInput!]!
    ) {
      desUpdateComponentRevisionParameters(
        input: {
          componentId: $componentId
          releaseNote: $releaseNote
          replaceExisting: $replaceExisting
          parameters: $parameters
        }
      ) {
        componentId
      }
    }
    """

    variables = {
        "componentId": component_id,
        "releaseNote": release_note,
        "replaceExisting": replace_existing,
        "parameters": parameters,
    }
    return run_graphql_query(query, variables)


def main():
    if not ACCESS_TOKEN or ACCESS_TOKEN == "PASTE_ACCESS_TOKEN_HERE":
        raise ValueError("Paste your ACCESS_TOKEN into update_component.py before running the script.")

    component_id = COMPONENT_ID
    if not component_id or component_id == "PASTE_COMPONENT_ID_HERE":
        if not COMPONENT_NAME:
            raise ValueError("Set COMPONENT_ID or COMPONENT_NAME.")
        component_id = find_component_id_by_name(WORKSPACE_URL, COMPONENT_NAME)

    result = update_component_parameters(
        component_id=component_id,
        release_note=RELEASE_NOTE,
        parameters=PARAMETERS,
        replace_existing=REPLACE_EXISTING,
    )

    output = {
        "workspaceUrl": WORKSPACE_URL,
        "inputComponentId": component_id,
        "newComponentId": result["data"]["desUpdateComponentRevisionParameters"]["componentId"],
        "replaceExisting": REPLACE_EXISTING,
        "parametersWritten": PARAMETERS,
    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    try:
        main()
    except SSLError as exc:
        print("TLS certificate verification failed while connecting to Nexar.")
        print("If needed in your environment, keep VERIFY_TLS = False.")
        print(f"Request failed: {exc}")
        raise
