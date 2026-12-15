FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY corpus ./corpus
COPY evals ./evals
RUN pip install --no-cache-dir ".[anthropic]"
EXPOSE 8780
CMD ["trialmatch", "serve", "--port", "8780"]
