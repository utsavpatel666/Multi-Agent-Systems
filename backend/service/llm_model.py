from dotenv import load_dotenv
from langchain_groq import ChatGroq
import os


load_dotenv()

groq_api_key = os.getenv("GROQ_API_KEY")

llm = None

if groq_api_key:
    llm = ChatGroq(
        model="llama-3.3-70b-versatile",
        temperature=0.7,
        api_key=groq_api_key,
        max_retries=0,
        timeout=10
    )




