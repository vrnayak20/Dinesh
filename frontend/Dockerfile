# Use an official Node.js image
FROM node:18-alpine

# Set the working directory inside the container
WORKDIR /app

# Copy package.json first to cache dependencies
COPY package.json .
RUN npm install

# Copy the rest of the frontend code
COPY . .

# Tell Docker what command to run when the container starts
CMD ["npm", "start"]