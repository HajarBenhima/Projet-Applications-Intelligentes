import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// En développement, Vite transmet les appels à l'API FastAPI (uvicorn sur le port 8000).
// Pour le navigateur, la page et l'API ont alors la même adresse : le cookie de connexion
// est envoyé automatiquement et le CORS n'est pas nécessaire (docs/auth.md).
const API_TARGET = 'http://127.0.0.1:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': { target: API_TARGET, ws: true }, // ws : WebSocket de la webcam (C4)
      '/health': API_TARGET,
    },
  },
})
