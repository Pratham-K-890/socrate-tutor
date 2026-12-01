export const USE_MOCKS = false;
export const MOCK_OVERRIDES = {};          // nothing mocked any more
// Set VITE_API_URL on Vercel/Render to the deployed backend; falls back to localhost for local dev.
export const BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '');
export const STUCK_OVERRIDE = 60;          // seconds of inactivity before asking "Do you want a hint?"
