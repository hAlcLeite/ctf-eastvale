FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y sqlite3 libsqlite3-dev && rm -rf /var/lib/apt/lists/*

# Copy only requirements first for caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the app code
COPY . .

# Ensure persistent folders exist
RUN mkdir -p instance uploads migrations support tools static templates



# Expose the port the app runs on (adjust if needed)
EXPOSE 7000

# Command to run the app
CMD ["python", "app.py"]
