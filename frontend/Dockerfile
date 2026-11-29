# --- Build the React app ---------------------------------------------------------------------
FROM node:22-alpine AS build
WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .

# Optional: pass real Supabase settings at build time to switch on account sign-in.
# Left empty, the app runs in demo mode (EMT / ER open without an account).
ARG VITE_SUPABASE_URL=""
ARG VITE_SUPABASE_ANON_KEY=""
ARG VITE_ER_SMS_NUMBER=""
ENV VITE_SUPABASE_URL=$VITE_SUPABASE_URL \
    VITE_SUPABASE_ANON_KEY=$VITE_SUPABASE_ANON_KEY \
    VITE_ER_SMS_NUMBER=$VITE_ER_SMS_NUMBER

RUN npm run build

# --- Serve it with nginx, proxying /api, /ws and /health to the backend -----------------------
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
