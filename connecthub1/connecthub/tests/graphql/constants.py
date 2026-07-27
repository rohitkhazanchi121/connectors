# tests/connecthub/constants.py

GRAPHQL_ENDPOINT = "https://test-graphql.endpoint/graphql"
TEST_TOKEN = "mocked_token"
INVALID_TOKEN = "bad-token"

TEST_QUERY = """
query optiNumerical {
  numericalData(
    attributeType: "stockpile",
    connectionType: "exit",
    isForecast: 0,
    startTime: "2024-01-01T00:00:00Z",
    endTime: "2024-01-02T00:00:00Z",
    locationIds: [4, 5],
    metricIds: [A, B]
  ) {
    property_id
    location_id
    is_forecast
    start_time
    property_value
    quantity
    total_weight
    support
  }
}
"""
EMPTY_QUERY = "query {}"

GRAPHQL_SUCCESS_RESPONSE = {
    "data": {
        "getMetrics": [
            {"timestamp": "2024-01-01", "value": 10},
            {"timestamp": "2024-01-02", "value": 42},
        ]
    }
}

GRAPHQL_EMPTY_DATA = {"data": {}}
GRAPHQL_UNEXPECTED_PAYLOAD = {"unexpected": {}}
GRAPHQL_ERROR_RESPONSE = {"errors": [{"message": "Something went wrong"}]}
