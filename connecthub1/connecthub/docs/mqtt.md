# MQTTClient

The `MQTTClient` is a wrapper around the paho-mqtt client. This wrapper handles setting up authentication
flows suitable to our projects and a retry mechanism.

# Table of Contents
- [Useful Links](#useful-links)
- [Contacts](#contacts)
- [Features](#features)
- [Local Installation](#local-installation)
- [Usage](#usage)
     - [Publish](#publish-usage)
     - [Subscribe](#subscribe-usage)
     - [Methods](#methods)
     - [Error Handling](#error-handling)
     - [Environment Variables](#environment-variables)
     - [Logging](#logging)
     - [Testing](#testing)
- [Argo Implementation](#argo-helminfra-implementation)
     - [Install Connecthub On Dockerfile](#1-install-connecthub-on-dockerfile)
     - [Inject Env Variables Into Container](#2-injecting-environment-variables-into-container)
     - [Setup Cert Files Within Container](#3-setup-relation-between-cert-paths-and-values)
     - [Instantiate and Use MQTTClient](#4-instantiate-and-use-mqqtclient-in-code)

## Useful Links
- [[ADG] How to Connect to DA Platform HiveMQ](https://teckresources.atlassian.net/wiki/spaces/DAP/pages/5795151944/ADG+How+to+Connect+to+DA+Platform+HiveMQ)

## Contacts
- Jincy Jose
- Neil Guzman
- Carlos Azevedo
- Jan Schnider

## Features

- **Flexible Authentication**:
  - Supports access credentials and client certificate authentication.
  - Supports custom JWT auth password with client certificate authentication.
- **Secure Connection to Broker**: Mutual TLS provides encrypted client and server communications.
- **Retry Mechanism**: Configurable retry logic on failure to publish to broker.
- **Logging**: Comprehensive logging and integration with paho-mqtt logging.

---

## Local Installation

1. Clone the repository:
   ```bash
   git clone git@github.com:TeckResources/pro-opti-connecthub.git
   cd pro-opti-connecthub
   ```

2. Install dependencies:    
   ```bash 
   poetry install
   ```

3. Set up environment variables:
   ```bash 
   # SSL configuration settings
   MQTT_CA_CRT_PATH=placeholder
   MQTT_CLIENT_CRT_PATH=placeholder
   MQTT_CLIENT_KEY_PATH=placeholder
   MQTT_CLIENT_KEY_PASSWORD=placeholder
   SSL_VERIFY_MODE=placeholder
   
   # Client configuration settings
   HIVE_MQ_ENDPOINT=placeholder
   MQTT_PORT=placeholder
   MQTT_KEEPALIVE=placeholder
   MQTT_USERNAME=placeholder
   MQTT_PASSWORD=placeholder
   MQTT_PUBLISH_RETRIES=placeholder
   
   # JWT configuration settings
   TDP_TENANT_ID=placeholder
   TDP_CLIENT_ID=placeholder
   TDP_CLIENT_SECRET=placeholder
   HIVE_AAD_SCOPE=placeholder
   HIVE_AAD_GRANT_TYPE=placeholder
   ```
---
### Usage
It is recommended that client usage should be separated due to how subscribe typically requires a blocking loop
to process data. However, you should be able to do both using the same client.

### Publish Usage
1. Simple example of publish usage in a fastapi app
   ```python 
   from typing import AsyncIterator, TypedDict
   from contextlib import asynccontextmanager
   from fastapi import FastAPI, Request
   from connecthub.mqtt import MQTTClient
   
   class State(TypedDict):
       mqtt_client: MQTTClient
   
   @asynccontextmanager
   async def lifespan(app: FastAPI) -> AsyncIterator[State]:
       mqtt_client = MQTTClient()
       await mqtt_client.connect_and_loop_start()
       yield {"mqtt_client": mqtt_client}
       mqtt_client.disconnect()
   
   app = FastAPI(lifespan=lifespan)
   
   @app.post("/publish/")
   async def publish(topic: str, message: str, request: Request):
       client = request.state.mqtt_client
       is_success = await client.publish(topic, message, 0)
       return {"success": is_success"}
   ```
   The lifespan is used to allow usage with multiple workers if using something like gunicorn.

   `publish` will retry `MQTT_PUBLISH_RETRIES` amount of times if it fails to send to the broker.


2. Simple example of publish usage as a standalone
   ```python
   import asyncio
   from connecthub.mqtt import MQTTClient
   
   client = MQTTClient()
   asyncio.run(client.connect_and_loop_start())
   asyncio.run(client.publish("topic", "message", 0))
   client.disconnect()
   ```

### Subscribe Usage
1. Simple example of subscribe usage
   ```python
   import asyncio
   from connecthub.mqtt import MQTTClient
   
   client = MQTTClient()
   is_success = asyncio.run(client.connect())
   if not is_success:
       raise RuntimeError("Could not connect to broker after several retries.")
   
   def on_connect(client, userdata, flags, reason_code, properties):
       # subscribe on on_connect so that reconnect will re-subscribe
       client.subscribe("topic/#", 0)
   
   def on_message(client, userdata, msg):
       # gets called when message gets sent to any "topic/#" except "topic/specific"
       print(f"{msg.topic}: {msg.payload}")
   
   def on_second_topic_message(client, userdata, msg):
       # gets called when message gets sent to "topic/specific"
       print(f"{msg.topic}: {msg.payload} from other topic callback")
   
   client.on_connect = on_connect
   client.on_message = on_message
   client.register_additional_message_callback("topic/specific", on_second_topic_message)
   client.loop_forever()
   ```

---
### Methods
1. [`__init__`](connecthub/mqtt.py#L193)

    Initializes the [`MQTTClient`](connecthub/mqtt.py#L134) with the following parameters:

    - `client_name`: Easy to remember name for parsing logs.
    - `client_settings`: Settings for connecting to the MQTT broker.
    - `ssl_settings`: Settings for setting up TLS.
    - `jwt_settings`: Settings for JWT password authentication.

1. [`connect`](connecthub/mqtt.py#L315)

    Call to connect to broker.

1. [`connect_and_loop_start`](connecthub/mqtt.py#L323)

    Call to connect to broker and start loop (mainly for publish usage). 
    This will automatically start a token refresh loop to handle workload identity authentication needs.

1. [`loop_forever`](connecthub/mqtt.py#L342)

    Start a blocking network loop (mainly for subscribe usage).
    This WILL NOT start a token refresh loop so the user needs to handle workload identity authentication needs.

1. [`disconnect`](connecthub/mqtt.py#L337)

    Call to stop connection to broker.

1. [`publish`](connecthub/mqtt.py#L349)

    Send a message to the broker and attempt to retry a couple of times.

1. [`register_additional_message_callback`](connecthub/mqtt.py#L380)

    Register an additional callback to another topic under the main one.

---

### Error Handling
The `MQTTClient` class raises and logs the following exceptions:

- `RuntimeError`:
  - No valid authentication found.
  - No access token from JWT auth flow.
  - Failure to publish message to broker.
- `HTTPError`: Failure during JWT auth flow.

---

### Environment Variables

#### SSL Configuration Environment Variables
- `MQTT_CA_CRT_PATH`: The CA cert path. Optional. If None, TLS is ignored.
- `MQTT_CLIENT_CRT_PATH`: The client cert path. Optional. If None, certificate authentication is not used.
- `MQTT_CLIENT_KEY_PATH`: The client key path. Optional.
- `MQTT_CLIENT_KEY_PASSWORD`: The client key password. Optional.
- `SSL_VERIFY_MODE`:
  - `0` - CERT_NONE
  - `1` - CERT_OPTIONAL
  - `2` (default) - CERT_REQUIRED


#### Client Configuration Environment Variables
- `HIVE_MQ_ENDPOINT`: Hostname of broker. Default `localhost`.
- `MQTT_PORT`: Port of broker. Default `8883`.
- `MQTT_KEEPALIVE`: Keepalive of connection. Default `60`.
- `MQTT_USERNAME`: Username for broker. Optional. If None, access credentials is not used.
- `MQTT_PASSWORD`: Password for broker. Optional.
- `MQTT_PUBLISH_RETRIES`: Number of retry attempts before considering publish as failure. Default `5`.


#### JWT Configuration Environment Variables
- `TDP_TENANT_ID`: Teck tenant ID. Optional. If None, JWT auth flow is ignored.
- `TDP_CLIENT_ID`: Client ID for service principal.
- `TDP_CLIENT_SECRET`: Secret for service principal.
- `HIVE_AAD_SCOPE`: Scope for JWT auth flow.
- `HIVE_AAD_GRANT_TYPE`: Grant type for JWT auth flow.

---

### Logging
The `MQTTClient` class uses a logger to log important events and errors.

It also integrates the logger to the inner paho-mqtt client to log useful
messages from the inner client.

---

### Testing
Run the test suite using pytest:

```bash
pytest tests/mqtt
```

## Argo Helm/Infra Implementation
This section describes how to setup the container for running your MQTTClient using Poetry, Docker, Helm, and Infra repository structures common to our argo implementations at DA.

### 1. Install Connecthub on Dockerfile
In your dockerfile you will need to inject build-args that will allow you to install connecthub from our private package index into your container.

The Major Steps of this are:
- in your poetry pyproject.toml:
     - add `connecthub = {version = "^x.y.z", source = "Pro-opti"}` 
     - to `[tool.poetry.dependencies]` 
- in your dockerfile ensure that this source is defined
```
SHELL ["/bin/bash", "-c"]
RUN <<EOR
  pip install poetry "poetry==1.8.3"
  org="$(echo -n "${AZDO_ORG}" | awk -F/ '{print $(NF-1)}')"
  while read feed_spec; do
    project=''
    feed="$feed_spec"
    if [[ "$feed_spec" == *"/"* ]]; then
      project="$(echo -n "$feed_spec" | cut -d / -f 1)/"
      feed="$(echo -n "$feed_spec" | cut -d / -f 2)"
    fi
    poetry source add --priority=primary "$feed_spec" "https://pkgs.dev.azure.com/${org}/${project}_packaging/${feed}/pypi/simple/"
    poetry config "http-basic.$feed_spec" poetry "${AZDO_TOKEN}"
  done < <(echo "${AZDO_FEEDS}" | tr ',' '\n')
EOR
```
- add ARGS to the dockerfile injecting the required AZDO build-args
```
ARG \
  AZDO_ORG="https://dev.azure.com/GalileoDigital/" \
  AZDO_TOKEN="test" \
  AZDO_FEEDS="Pro-opti"
ENV \
  PYTHONPATH=/usr/src \
  POETRY_NO_INTERACTION=1 \
  POETRY_VIRTUALENVS_IN_PROJECT=1 \
  POETRY_VIRTUALENVS_CREATE=1 \
  POETRY_CACHE_DIR=/tmp/poetry_cache
```

Here is an example from `pro-opti-dataprep`  
- [pyproject.toml](https://github.com/TeckResources/pro-plant-opti-dataprep/blob/main/materializer/pyproject.toml)
- [Dockerfile](https://github.com/TeckResources/pro-plant-opti-dataprep/blob/1d95e02a2cafc9c3dd24eaf971fb4bd4233e640e/materializer/Dockerfile)
- [azure-build-pipeline.yml](https://github.com/TeckResources/pro-plant-opti-dataprep/blob/main/azure-build-pipeline.yml)

### 2. Injecting Environment Variables Into Container
Once you have this set up in your build repo you will also need to make changes in your helm and infra repositories to inject the newly required arguments into your container when they are deployed. This list should cover anything that is site or environment specific in the [Environment Variables](#environment-variables) plus the build arguments introduced in your dockerfile.
- SSL Configuration
- Client Configuration
- JWT Configuration
- AZDO ORG/FEED/TOKEN

Here is an example for the materializer in `plant-opti-helm`  
-[materializer-deployment.yaml](https://github.com/TeckResources/pro-opti-helm/blob/f74d688305df482b66a3b5372919c43807118017/pro-opti/templates/materializer/materializer-deployment.yaml)
-(default)[pro-opti/values.yaml](https://github.com/TeckResources/pro-opti-helm/blob/main/pro-opti/values.yaml)

Note that the following a secret-backed rather than non-sensitive configuration.
```yaml
            - name: CLIENT_CRT
              valueFrom:
                secretKeyRef:
                  name: pro-opti-hivemq-client-cert
                  key: tls.crt
            - name: CLIENT_CRT_PRIVATE_KEY
              valueFrom:
                secretKeyRef:
                  name: pro-opti-hivemq-client-cert
                  key: tls.key
            - name: CA_CRT
              valueFrom:
                secretKeyRef:
                  name: teck-trust-bundle
                  key: ca-bundle.pem
            - name: TDP_CLIENT_SECRET
              valueFrom:
                secretKeyRef:
                  name: tdp-connection-password
                  key: attribute.value
```

### 3. Setup Relation Between Cert Paths and Values
There is an additional gotcha to consider when setting these up in that some of the environment variables are related where one is the PATH to a file containing the other. This is not set up automatically in helm since it requires making changes container-side, which will need to be accounted for when you are running that container at run-time.

Specifically:
- `CA_CRT` should be values found in file at `MQTT_CA_CRT_PATH`
- `CLIENT_CRT` should be values found in file at `MQTT_CLIENT_CRT_PATH`
- `CLIENT_CRT_PRIVATE_KEY` should be values found in file at `MQTT_CLIENT_KEY_PATH`

One way to set this up would be with a helper function like below:  
```python
def initialize_mqtt_cert_files():
    # certification files MQTT init
    with open(os.getenv("MQTT_CA_CRT_PATH"), "w") as file:
        file.write(os.getenv("CA_CRT"))
        file.close()

    with open(os.getenv("MQTT_CLIENT_CRT_PATH"), "w") as file:
        file.write(os.getenv("CLIENT_CRT"))
        file.close()

    with open(os.getenv("MQTT_CLIENT_KEY_PATH"), "w") as file:
        file.write(os.getenv("CLIENT_CRT_PRIVATE_KEY"))
        file.close()
```

### 4. Instantiate and Use MQQTClient In Code
At this point it should be good to go and usage is as described in [Usage](#usage) section.