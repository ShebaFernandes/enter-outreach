import { defineConfig } from 'vite';
const backend=process.env.OUTREACH_UI_TEST==='1'?'http://127.0.0.1:8002':'http://127.0.0.1:8001';
export default defineConfig({server:{proxy:{'/api':backend,'/admin':backend}}});
