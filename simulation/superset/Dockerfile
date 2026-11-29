FROM apache/superset:6.1.0

USER root
RUN uv pip install --python /app/.venv/bin/python \
    psycopg2-binary==2.9.10 \
    sqlglot==28.10.1 \
    openpyxl==3.1.5 \
    'pydantic-settings>=2.0,<3' \
    'langchain>=1.1,<2' \
    'langchain-openai>=1.1,<2' \
    'langchain-anthropic==1.7.10' \
    'langchain-core==1.7.7' \
    'langgraph>=1.1,<2' \
    'onnxruntime==1.23.2' \
    'tokenizers>=0.21,<1' \
    'huggingface-hub>=0.30,<2' \
    'numpy>=1.26,<2' \
    'presidio-analyzer>=2.2,<3' \
    'presidio-anonymizer>=2.2,<3' \
    'redis>=5,<6' \
    'spacy>=3.7,<4' \
    'fastmcp>=2.13,<3'
RUN install -d -o superset /app/embedding_models
USER superset
