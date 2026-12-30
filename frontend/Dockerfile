FROM node:24-alpine
WORKDIR /srv
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
EXPOSE 4300
CMD ["npx", "vite", "--host", "0.0.0.0", "--port", "4300", "--strictPort"]
