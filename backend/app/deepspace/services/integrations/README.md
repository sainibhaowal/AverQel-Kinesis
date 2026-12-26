# DeepSpace Service Integrations (`services/integrations`)

## Overview

`app/deepspace/services/integrations/` groups DeepSpace's external bridges and media/web/provider adapters into **5 cohesive subpackages**. Only `__init__.py` and `README.md` remain at root.

## Directory Tree

```text
app/deepspace/services/integrations/
├── __init__.py
├── README.md
├── browser/                  # Browser automation runtime, reader, and storage bridge
│   ├── __init__.py
│   ├── README.md
│   ├── browser_reader.py
│   ├── browser_runtime.py
│   └── browser_storage_bridge.py
├── web/                      # URL reader, web search, and outbound webhooks
│   ├── __init__.py
│   ├── README.md
│   ├── url_reader.py
│   ├── web_search.py
│   └── webhooks.py
├── media/                    # Media generation and voice synthesis/STT (including Sherpa)
│   ├── __init__.py
│   ├── README.md
│   ├── media_gen.py
│   ├── voice.py
│   └── voice_sherpa.py
├── providers/                # Model selection and provider circuit breaker
│   ├── __init__.py
│   ├── README.md
│   ├── model_selection.py
│   └── provider_circuit.py
└── bridges/                  # ACP bridge, host access gate, and telemetry event helpers
    ├── __init__.py
    ├── README.md
    ├── acp_bridge.py
    ├── host_access.py
    └── telemetry_events.py
```
