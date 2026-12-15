import json
import os
import subprocess

from dotenv import load_dotenv
from groq import Groq

load_dotenv()
client = Groq(api_key=os.environ["GROQ_API"])
MODEL = os.environ["MODEL"]