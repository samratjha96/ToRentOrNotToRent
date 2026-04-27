FROM python:3.12-slim

WORKDIR /app

# Install uv
RUN pip install --no-cache-dir uv

# Copy application
COPY app.py homebuyer.py ./

# Expose port
EXPOSE 8739

# Run the application using uv (reads PEP 723 inline dependencies)
CMD ["uv", "run", "app.py", "--host", "0.0.0.0", "--port", "8739"]
