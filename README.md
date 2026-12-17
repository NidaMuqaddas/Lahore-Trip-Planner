# Lahore Day-Trip Planner

This is a Lahore trip planner with six chosen venues having all information with estimated costing and travel time.

## Project Files
- `Data/Venues/` – Reference text cards for six Lahore attractions (hours, fees, indoor/outdoor type, visit duration).
- `Data/TABLE.csv` – Estimated travel durations and transport costs between venue pairs.
- `Nida's AI project.json` – Exported Langflow visual workflow (without API keys).
- `app.py` – FastAPI backend connecting the web form to Langflow, validating routes against saved data, and running optional Exa web search.
- `index.html` – Browser interface for submitting trip preferences and viewing validated schedules and sources.

## Setup & Run Instructions
1. Install Python dependencies:
   ```bash
   pip install fastapi uvicorn requests python-dotenv
   ```
2. Create a `.env` file in the project root with your own keys:
   ```env
   LANGFLOW_URL=http://127.0.0.1:7860
   LANGFLOW_FLOW_ID=your_flow_id
   LANGFLOW_API_KEY=your_langflow_api_key
   EXA_API_KEY=your_exa_api_key
   ```
3. Start Langflow Desktop and make sure your flow is active.
4. Start the backend server:
   ```bash
   uvicorn app:app --reload --port 8000
   ```
5. Open `index.html` in your web browser.

## Sample Prompts
- **Budget & Indoor Check (Search OFF):** `Plan a Saturday visit from 10:00 to 14:00 for up to PKR 2,000 per person. Include one indoor stop.`
- **Official Closure Check (Search ON):** `Plan a visit on Monday, 4 January 2027, 10:00 to 14:00, for up to PKR 2,000 per person. Consider Lahore Museum for the indoor stop and check its official hours before I go.`
- **Constraint Failure Test:** `Plan a Saturday visit from 10:00 to 14:00 for up to PKR 100 per person.`
-