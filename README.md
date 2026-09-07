# SE7ENX — KNX Smart Room Controller

A local web-based KNX Smart Room Controller designed for controlling and monitoring building automation devices through a clean dashboard interface.

SE7ENX provides a simple control layer between a KNX installation and a modern web dashboard, with support for device actions, state feedback, voice-control components, and a modular Python architecture.

## Demo

Dashboard demonstration:

[![SE7ENX Dashboard Demo](https://img.youtube.com/vi/lMxjzDLOLpM/maxresdefault.jpg)](https://www.youtube.com/watch?v=lMxjzDLOLpM)

**YouTube:** https://www.youtube.com/watch?v=lMxjzDLOLpM

> The video is a short demonstration of the SE7ENX dashboard and how the controller interface operates.

---



## Dashboard

![SE7ENX KNX Dashboard](https://github.com/Ab40D/se7enx-knx-controller/blob/main/knx%20dashboard.png)

The SE7ENX dashboard provides a web-based interface for monitoring and controlling the KNX smart room installation.

## Overview

SE7ENX is a local KNX control platform developed as a practical Smart Building / Building Automation project.

The project focuses on connecting a KNX installation with a lightweight web interface while keeping the control logic modular and extensible.

The system is designed around the following concept:

```text
                    ┌─────────────────────┐
                    │    Web Dashboard     │
                    │      Browser        │
                    └──────────┬──────────┘
                               │
                               ▼
                    ┌─────────────────────┐
                    │    SE7ENX Server    │
                    │    Python / API     │
                    └──────────┬──────────┘
                               │
                ┌──────────────┴──────────────┐
                │                             │
                ▼                             ▼
       ┌─────────────────┐          ┌─────────────────┐
       │   Action Engine │          │   Voice Layer   │
       │                 │          │ STT / TTS / NLP │
       └────────┬────────┘          └────────┬────────┘
                │                            │
                └──────────────┬─────────────┘
                               ▼
                    ┌─────────────────────┐
                    │     KNX Adapter     │
                    └──────────┬──────────┘
                               │
                               ▼
                    ┌─────────────────────┐
                    │    KNX Installation │
                    │  Devices / Actuators│
                    └─────────────────────┘
```

---

## Key Features

* Local KNX device control
* Web-based control dashboard
* KNX state and feedback handling
* Modular Python architecture
* Action engine for device commands
* KNX adapter abstraction
* Configurable KNX connection
* Voice-control components
* Speech-to-text integration
* Text-to-speech integration
* Intent parsing and command handling
* Automated test suite
* Example KNX configuration
* Designed for Smart Building / BMS experimentation

---

## Technology Stack

### Core

* Python
* FastAPI
* Pydantic
* xknx
* WebSockets
* HTML / JavaScript

### KNX

* KNX
* KNXnet/IP
* Group Addresses
* KNX tunneling
* DPT handling
* KNX device state feedback

### Voice

* Faster-Whisper
* Piper TTS
* Voice intent processing
* Arabic / French / English command processing

### Development

* Pytest
* Virtual environments
* Modular Python packages

---

## Project Structure

```text
se7enx-project/
│
├── config/
│   ├── knx.example.yaml
│   └── ...
│
├── se7enx_knx/
│   ├── __init__.py
│   ├── config.py
│   ├── transport.py
│   ├── knx_adapter.py
│   ├── dpt.py
│   ├── action_engine.py
│   ├── state.py
│   ├── server.py
│   ├── dashboard_html.py
│   │
│   ├── voice/
│   │   ├── agent.py
│   │   ├── cli.py
│   │   ├── intents.py
│   │   ├── responses.py
│   │   ├── stt.py
│   │   └── tts.py
│   │
│   └── ...
│
├── tests/
│   └── ...
│
├── run_dashboard.py
├── requirements.txt
├── pytest.ini
├── .gitignore
└── README.md
```

---

## Architecture

The project is separated into several logical layers.

### Dashboard

The dashboard provides the user interface for interacting with the KNX installation.

It allows the user to send commands and observe device states through a browser.

### Server

The server exposes the application interface and connects the dashboard with the internal SE7ENX control system.

### Action Engine

The action engine handles high-level device actions and translates them into operations understood by the KNX layer.

### KNX Adapter

The KNX adapter provides the communication interface between SE7ENX and the KNX network.

This abstraction keeps KNX communication separated from the rest of the application.

### State Management

The state layer maintains information about device states and feedback received from the KNX installation.

### Voice Layer

The voice subsystem provides the foundation for voice-controlled smart-room operations.

It includes:

* Speech-to-text
* Intent recognition
* Command processing
* Response generation
* Text-to-speech

---

## Installation

Clone the repository:

```bash
git clone git@github.com:Ab40D/se7enx-knx-controller.git
cd se7enx-knx-controller
```

Create a Python virtual environment:

```bash
python -m venv .venv
```

Activate it:

### Linux / macOS

```bash
source .venv/bin/activate
```

### Windows

```powershell
.venv\Scripts\activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

---

## Configuration

Create your local KNX configuration from the provided example:

```bash
cp config/knx.example.yaml config/knx.yaml
```

Then edit:

```bash
nano config/knx.yaml
```

Configure the parameters according to your KNX installation.

Example:

```yaml
connection_mode: "tunneling"

router_ip: null

individual_address: "1.1.100"
```

> `config/knx.yaml` is intentionally excluded from Git because it contains local installation-specific configuration.

---

## Running the Dashboard

Start the dashboard with:

```bash
python run_dashboard.py
```

The server will start locally and expose the dashboard through the configured host and port.

Open the displayed address in a web browser.

For example:

```text
http://127.0.0.1:8000
```

The exact address depends on the configuration and launch parameters.

---

## Testing

The project includes an automated test suite.

Run:

```bash
pytest
```

The test suite covers the main application components, including:

* Configuration
* KNX logic
* DPT handling
* Actions
* State management
* Voice intent processing
* Server functionality

Some voice-related tests may require local speech models such as Faster-Whisper or Piper.

---

## KNX Integration

SE7ENX is designed to work with a KNX installation through KNXnet/IP.

The general communication flow is:

```text
SE7ENX Dashboard
       │
       ▼
SE7ENX Server
       │
       ▼
Action Engine
       │
       ▼
KNX Adapter
       │
       ▼
KNXnet/IP
       │
       ▼
KNX Bus
       │
       ▼
Actuators / Sensors
```

This architecture makes it possible to use the project as a foundation for Smart Room and Building Automation experiments.

---

## Voice Control

The project also contains a voice-control layer designed for local operation.

The conceptual pipeline is:

```text
Microphone
    │
    ▼
Speech-to-Text
    │
    ▼
Intent Detection
    │
    ▼
Command / Action Engine
    │
    ▼
KNX
    │
    ▼
Building Device
```

The voice layer is designed to support natural commands across multiple languages.

---

## Security Considerations

SE7ENX is primarily designed as a local development and experimentation platform.

Before deploying it on a production or exposed network, additional security controls should be implemented, including:

* Authentication and authorization
* HTTPS / TLS
* Network segmentation
* Access control
* Input validation
* Rate limiting
* Secure API exposure
* Protection of KNX control endpoints
* Restricted network binding

Do not expose an unauthenticated KNX control interface directly to the Internet.

---

## Development Goals

The project is part of a broader Building Automation engineering path focused on:

```text
HVAC
  │
  ▼
Modbus
  │
  ▼
BACnet
  │
  ▼
KNX
  │
  ▼
PLC / SCADA
  │
  ▼
Networking
  │
  ▼
BMS
  │
  ▼
OT / ICS Security
```

SE7ENX specifically explores the integration of:

* KNX
* Smart Rooms
* Building Automation
* Local AI
* Voice Interfaces
* Web-based control
* Digital Building concepts

---

## Roadmap

Potential future improvements include:

* Improved dashboard UI
* More KNX datapoint types
* Expanded device support
* Advanced scenes
* Scheduling
* Automation rules
* Better state synchronization
* User authentication
* Role-based access control
* Secure remote access
* Energy monitoring
* HVAC integration
* BACnet integration
* Modbus integration
* BMS dashboard integration
* Digital Twin integration
* Advanced local AI control

---

## Project Status

**Status:** Active Development

SE7ENX is currently a personal engineering project and experimentation platform for KNX, Smart Building, local AI, and Building Automation.

The architecture is intentionally modular so that additional building protocols and automation services can be integrated later.

---

## Author

**Abdelkhalek Mammeri**

Industrial Electronics / Building Automation

Interested in:

* Building Management Systems (BMS)
* Building Automation
* KNX
* BACnet
* Modbus
* HVAC
* PLC / SCADA
* Industrial IoT
* OT / ICS Security

---

## License

This project is currently intended primarily for educational, experimental, and portfolio purposes.

See the repository for the applicable license and usage terms.

---

## Demo

Watch the SE7ENX dashboard demonstration:

**YouTube:** https://www.youtube.com/watch?v=lMxjzDLOLpM

**GitHub:** https://github.com/Ab40D/se7enx-knx-controller
