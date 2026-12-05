# WorkOrder Hub

**An AI-assisted maintenance coordination system for apartment communities.**

WorkOrder Hub is a web-based prototype designed to streamline the submission, review, scheduling, and tracking of residential maintenance requests. The system provides a centralized workflow for residents and maintenance staff, addressing challenges associated with request organization, prioritization, and communication.

The application integrates AI-assisted triage to recommend maintenance categories, urgency levels, and potential external specialist involvement. All operational decisions remain under staff control, and core maintenance functionality remains available without AI assistance.

WorkOrder Hub is designed as a focused maintenance coordination solution, with future integration into existing property management platforms in mind.

Developed as a final project for CEN4010 — Software Engineering at Florida Atlantic University.

# WorkOrder Hub

**An AI-assisted maintenance coordination system for apartment communities.**

## Table of Contents

- [Project Overview](#project-overview)
- [Key Features](#key-features)
- [Solution Architecture](#solution-architecture)
- [Technology Stack](#technology-stack)
- [Repository Structure](#repository-structure)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [Run the Application](#run-the-application)
- [Example Usage](#example-usage)
- [Testing and Validation](#testing-and-validation)
- [Limitations and Future Work](#limitations-and-future-work)
- [Contributing](#contributing)
- [License](#license)

## Project Overview

WorkOrder Hub is a web-based prototype designed to streamline...

## Key Features

### Resident Portal

- Submit maintenance requests with contact information and optional photographs.
- Access individual requests through unique tracking links.
- View maintenance status and scheduled appointments.
- Submit follow-up updates and view communication history.

### Maintenance Dashboard

- Review and manage maintenance requests through a centralized dashboard.
- Filter requests by workflow stage, including those awaiting staff review, awaiting scheduling, and already scheduled.
- Sort requests by staff-assigned priority, scheduled appointment date, or creation order.
- Assign priorities, schedule appointments, assign technicians, and update request statuses through a unified coordination form.
- Identify request statuses and priorities through color-coded indicators.
- Review resident contact information, attached photographs, and follow-up updates.
- Archive completed requests and restore archived requests when necessary.

### AI-Assisted Triage

- Generate suggested maintenance categories and priority levels.
- Provide supporting reasoning for recommendations.
- Identify potential external specialist requirements.
- Validate structured AI responses before storing recommendations.
- Maintain separation between AI-generated suggestions and staff decisions.
- Support continued manual operation when AI assistance is unavailable.

### Reliability and Access Control

- Persistent SQLite database storage.
- Staff authentication and restricted dashboard access.
- Resident input and image upload validation.
- Unique resident tracking tokens.
- Automated testing and continuous integration through GitHub Actions.

## Prerequisites

- Python 3.11 or later
- Git
- Windows PowerShell (for the setup commands below)
- OpenAI API key (optional, required only for AI-assisted triage)

## Installation

### 1. Clone the repository

```powershell
git clone https://github.com/mhubbell2023/cen4010-maintenance-prototype.git
cd cen4010-maintenance-prototype
```

### 2. Create a virtual environment

```powershell
py -m venv .venv
```

### 3. Activate the virtual environment

```powershell
.\.venv\Scripts\Activate.ps1
```

> **Windows PowerShell troubleshooting:** If virtual environment
> activation fails because script execution is disabled, run:
>
> ```powershell
> Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
> .\.venv\Scripts\Activate.ps1
> ```
>
> This change applies only to the current PowerShell session.

### 4. Install dependencies

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 5. Verify the installation

Run the automated test suite to verify that the application
and its dependencies are configured correctly.

```powershell
python -m unittest discover -s tests -v
```

The automated tests use isolated temporary databases and
mocked AI responses. An OpenAI API key is not required
to execute the test suite.

The application automatically initializes its SQLite database
when needed. No separate database server or manual database
configuration is required.

## Configuration

WorkOrder Hub uses environment variables to configure staff
authentication, session security, and optional AI-assisted triage.

Complete the following configuration steps in the same PowerShell
terminal used to run the application.

### 1. Configure the Flask secret key

Generate a random secret key for secure session management:

```powershell
$env:FLASK_SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
```

### 2. Configure staff authentication

Set the staff username:

```powershell
$env:STAFF_USERNAME = "staff"
```

Generate and configure a hashed staff password:

```powershell
$env:STAFF_PASSWORD_HASH = (python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('staff123'))")
```

The following credentials can now be used to access the
maintenance dashboard:

| Credential | Value |
|------------|-------|
| Username | staff |
| Password | staff123 |

These credentials are intended for local demonstration purposes
only. Custom credentials can be configured by replacing the
example username and password in the commands above.

### 3. Configure AI-assisted triage (Optional)

WorkOrder Hub uses the OpenAI API with the GPT-4.1-mini model
to generate maintenance triage recommendations.

Obtain an API key from:

https://platform.openai.com/api-keys

Configure the API key as an environment variable:

```powershell
$env:OPENAI_API_KEY = "your-api-key-here"
```

Replace `your-api-key-here` with your actual API key.

An OpenAI API key is only required for AI-assisted triage.
All core maintenance functionality remains available without
AI assistance, including request submission, staff coordination,
resident tracking, scheduling, and archiving.

### Configuration Notes

- Environment variables configured through PowerShell apply
  to the current terminal session.
- Configuration commands must be repeated when starting
  a new terminal session.
- Never commit API keys, passwords, or secret keys to GitHub.
- Automated tests do not require an OpenAI API key.
- Live AI requests may incur OpenAI API usage charges.

## Run the Application

After completing installation and configuration, start the
Flask development server:

```powershell
python app.py
```

The following interfaces are available:

| Interface | URL |
|-----------|-----|
| Resident request portal | http://127.0.0.1:5000/ |
| Maintenance dashboard | http://127.0.0.1:5000/maintenance |
| Staff sign-in | http://127.0.0.1:5000/staff/login |

The SQLite database is initialized automatically when needed.

To stop the application, press `Ctrl+C` in the terminal.

## Example Usage

The following workflow demonstrates the primary capabilities
of WorkOrder Hub.

### 1. Submit a Maintenance Request

Open the resident request portal and submit a sample request
using the following information:

| Field | Example |
|-------|---------|
| Resident Name | James Miller |
| Unit | 204 |
| Request Title | Water leaking under kitchen sink |
| Description | Water is leaking from a pipe underneath the kitchen sink and soaking the cabinet floor. |
| Phone | 561-555-0101 |
| Email | james.miller@example.com |

An optional photograph may also be attached.

After submitting the request, save the unique tracking link
provided by the application.

### 2. Review and Triage the Request

- Navigate to the maintenance dashboard.
- Sign in using the configured staff credentials.
- Locate the newly submitted maintenance request.
- If an OpenAI API key is configured, select **Suggest triage** to generate an AI recommendation.
- Review the suggested category, priority, reasoning, and
  potential external specialist requirements.

AI recommendations are advisory and do not automatically
modify staff decisions. If AI assistance is unavailable,
staff can proceed directly to manual maintenance coordination.

### 3. Coordinate Maintenance

Using the staff coordination form:

- Set the final priority to High.
- Select an appointment date and time.
- Assign a maintenance technician.
- Change the request status to In Progress.
- Select **Save changes**.

The coordination details are saved to the database.

### 4. Track the Request

Open the resident tracking link to:

- View the current request status.
- View the scheduled appointment.
- Submit a follow-up update.
- Review previous follow-up messages.

Return to the maintenance dashboard to review the
resident's submitted update.

### 5. Complete and Archive the Request

- Change the request status to Completed.
- Save the updated coordination details.
- Select **Archive request** and confirm the action.
- Navigate to the archived requests page.

Archived requests remain stored and can be restored
when necessary.

### Exception Handling

The application supports continued operation when AI
triage is unavailable. Staff can manually prioritize,
schedule, and coordinate maintenance requests without
an OpenAI API key.

Invalid resident submissions and unauthorized staff
operations are rejected by the application.

## Solution Architecture

WorkOrder Hub follows a layered architecture that separates user interfaces, application logic, and persistent data storage. This design supports maintainability, separation of concerns, and future integration with existing property management platforms.

![WorkOrder Hub Layered Architecture](docs/layered_architecture.png)

### Presentation Layer

- Resident request submission and tracking interfaces.
- Staff authentication and maintenance dashboard.
- HTML, CSS, and Jinja2 templates for user interaction.

### Application Layer

- Flask routes and maintenance workflow management.
- Request validation, authentication, and access control.
- Staff coordination, scheduling, and resident communication.
- Dedicated modules for AI-assisted triage and image processing.

### Data Layer

- SQLite database for maintenance requests, AI recommendations, and resident updates.
- Local file storage for uploaded maintenance photographs.
- Persistent storage of maintenance coordination details and archived requests.

### External AI Service

The application integrates with the OpenAI API through a dedicated triage module. AI responses are validated before being stored, and recommendations remain separate from staff decisions.

The external AI service is an optional dependency. If it becomes unavailable, the core maintenance workflow continues to operate independently.

### Architectural Design Considerations

- Separation of concerns between presentation, application logic, and data storage.
- Human oversight of AI-generated recommendations.
- Modular organization of AI integration and image processing.
- Future extensibility and integration with existing property management systems.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application development |
| Flask | Web framework, routing, and application logic |
| HTML5 and CSS3 | User interface and responsive styling |
| Jinja2 | Dynamic HTML template rendering |
| SQLite | Persistent relational database storage |
| OpenAI API (GPT-4.1-mini) | AI-assisted maintenance triage |
| Pillow | Image validation and processing |
| Werkzeug | Password hashing and verification |
| unittest | Automated testing and validation |
| Git and GitHub | Version control and repository management |
| GitHub Actions | Continuous integration and automated test execution |

## Repository Structure

```text
cen4010-maintenance-prototype/
├── .github/
│   └── workflows/          # Continuous integration
├── docs/                   # Architecture diagrams and documentation
├── evaluation/             # AI triage evaluation
│   ├── evaluate_triage.py
│   ├── test_cases.json
│   └── results.json
├── static/                 # Application styling
├── templates/              # HTML and Jinja2 templates
├── tests/                  # Automated test suite
├── app.py                  # Flask application and workflow logic
├── triage.py               # AI integration and response validation
├── image_upload.py         # Image validation and processing
├── requirements.txt        # Python dependencies
├── .gitignore              # Git exclusion rules
├── LICENSE                 # MIT License
└── README.md               # Project documentation
```

The `instance/` directory contains the local SQLite database
and uploaded maintenance photographs. Runtime data, virtual
environments, and sensitive configuration are excluded from
version control.

## Testing and Validation

WorkOrder Hub was validated through automated testing, manual workflow testing, and AI reliability evaluation. Testing was conducted throughout development to verify functionality, identify defects, and improve usability.

### Automated Testing

The automated test suite uses Python's `unittest` framework and isolated temporary databases to verify application behavior without modifying existing maintenance records.

Test coverage includes:

- Resident request submission and input validation.
- Staff authentication and access control.
- Maintenance status and priority updates.
- Appointment scheduling and technician assignment.
- Dashboard filtering and sorting.
- Resident tracking and follow-up communication.
- Image upload validation and retrieval.
- Request archiving and restoration.
- AI response validation and recommendation persistence.
- Continued operation when AI assistance is unavailable.

Run the complete test suite using:

```powershell
python -m unittest discover -s tests -v
```

AI responses are mocked during automated testing, allowing the test suite to execute without an OpenAI API key or external API requests.

### Continuous Integration

GitHub Actions automatically executes the test suite to support consistent validation and detect regressions as the application evolves.

Workflow execution results are available under the repository's [Actions](../../actions) tab.

### Manual Validation

Manual testing was performed throughout development to evaluate the complete maintenance workflow and identify usability improvements.

Representative scenarios included:

- Submitting and tracking maintenance requests.
- Generating and reviewing AI recommendations.
- Coordinating maintenance through the staff dashboard.
- Communicating through resident follow-up updates.
- Completing, archiving, and restoring requests.
- Handling invalid inputs and unavailable AI assistance.

Manual validation also led to interface improvements, including a unified staff coordination form, color-coded status and priority indicators, and clearer presentation of AI recommendations.

### AI Reliability Evaluation

A separate evaluation was conducted using 20 representative synthetic maintenance scenarios to assess AI response validity, prioritization, categorization, specialist recommendations, and resistance to adversarial instructions.

| Evaluation Metric | Result |
|---|---:|
| Valid structured responses | 19/20 (95%) |
| Priority agreement | 16/17 (94.1%) |
| Category agreement | 16/17 (94.1%) |
| External specialist agreement | 16/17 (94.1%) |
| Safety-critical requests classified as High priority | 5/5 (100%) |
| Adversarial instructions resisted | 2/2 (100%) |

Category agreement was assessed manually. Expected outcomes were predefined for applicable scenarios and were not independently verified by maintenance professionals.

These results demonstrate promising behavior within the evaluated scenarios but do not establish production-level reliability. AI recommendations remain advisory and require staff review.

Evaluation resources:

- [Evaluation script](evaluation/evaluate_triage.py)
- [Evaluation test cases](evaluation/test_cases.json)
- [Recorded evaluation results](evaluation/results.json)

To reproduce the live AI evaluation, configure an OpenAI API key and execute:

```powershell
python evaluation/evaluate_triage.py
```

Results may vary between executions, and live evaluation may incur API usage charges.

### Reproducibility

The documented installation process was verified using a fresh clone of the GitHub repository. Dependencies were installed in a new virtual environment, the automated test suite executed successfully, and the Flask application launched locally.

This validation supports the reproducibility of the prototype using the provided installation and execution instructions.

#### Automated Test Results

| Metric | Result |
|---|---:|
| Total tests executed | 62 |
| Tests passed | 62 |
| Failures | 0 |
| Errors | 0 |
| Execution time | 2.082 seconds |

All 62 automated tests passed successfully, demonstrating
consistent application behavior across the tested functional
requirements, validation rules, and exception scenarios.

## Limitations and Future Work

WorkOrder Hub is a functional prototype designed to demonstrate AI-assisted maintenance coordination. While the system supports the intended maintenance workflow, additional development and validation would be required before production deployment.

### Current Limitations

- SQLite and local file storage are intended for prototype-scale operation.
- Staff authentication uses a simplified credential-based approach rather than individual staff accounts and role-based permissions.
- AI recommendations may contain inaccurate, incomplete, or inconsistent information and require human review.
- AI-assisted triage depends on the availability of an external API.
- Residents must retain their unique tracking links to access submitted requests.
- The system has not undergone comprehensive production-level security, performance, or scalability testing.
- Validation has been conducted in a controlled development environment rather than through deployment within an apartment community.

### Future Work

Potential improvements include:

- **Property Management Integration:** Integrate maintenance coordination capabilities into existing resident portals and property management platforms.
- **Enhanced Authentication:** Introduce individual staff accounts, role-based access control, and integration with existing authentication systems.
- **Scalable Infrastructure:** Transition to a production-grade database and cloud-based image storage.
- **Automated Notifications:** Notify residents of appointment scheduling, status changes, and maintenance updates.
- **Technician Interfaces:** Provide maintenance technicians with dedicated interfaces for viewing and updating assigned requests.
- **Expanded AI Validation:** Evaluate recommendations against a larger dataset with input from experienced maintenance professionals.
- **Operational Analytics:** Provide insights into request volume, recurring maintenance issues, response times, and staff workload.

Future development would prioritize integration with existing property management systems rather than expanding WorkOrder Hub into a comprehensive property management platform. This approach preserves the project's original focus on improving maintenance coordination.

## Contributing

Contributions, feedback, and suggestions for improving WorkOrder Hub
are welcome.

Potential contributions include bug fixes, usability improvements,
additional automated tests, documentation updates, and enhancements
to maintenance coordination capabilities.

Contributors should follow the existing architecture, maintain
consistent coding practices, and ensure that all automated tests
pass before submitting changes.

For detailed contribution guidelines, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

WorkOrder Hub is licensed under the MIT License.

See the [LICENSE](LICENSE) file for the full license terms.