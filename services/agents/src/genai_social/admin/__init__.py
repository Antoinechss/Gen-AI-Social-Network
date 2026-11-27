"""Admin review tool (local use only): approve or reject posts waiting for review.

Run with `uv run python -m genai_social.admin` (needs GENAI_ADMIN_TOKEN). FastAPI with
server-rendered Jinja2 templates and HTMX; decisions are sent to the waiting
PostWorkflow run as its `review` signal.
"""
