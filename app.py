from flask import Flask, render_template, request
import google.generativeai as genai
import mysql.connector
import psycopg2
from pymongo import MongoClient
from dotenv import load_dotenv
import os
from cachetools import cached, LRUCache
import json

# Load Gemini API key from .env
load_dotenv()
genai.configure(api_key=os.getenv("GOOGLE_API_KEY"))
model = genai.GenerativeModel("gemini-2.5-pro")

# LRU cache for query -> SQL mapping
query_sql_cache = LRUCache(maxsize=100)

app = Flask(__name__)

@cached(query_sql_cache)
def generate_sql(query, db_type):
    prompt = f"""
    You are an expert SQL assistant.
    Convert the following natural language question into a syntactically correct SQL query for {db_type}:
    "{query}"
    Do NOT include any code fences, markdown, quotes, or explanations. Only provide the raw SQL query without formatting.
    """
    response = model.generate_content(prompt)
    return response.text.strip()

@app.route("/", methods=["GET", "POST"])
def index():
    query = ""
    sql_query = ""
    mongo_generated_query = ""
    result = []
    error = ""
    db_type = "postgresql"  # Default
    db_details = {}
    mongo_db = ""
    mongo_collection = ""
    mongo_document_str = ""
    mongo_delete_filter_str = ""

    if request.method == "POST":
        query = request.form.get("query")
        db_type = request.form.get("db_type")
        db_details['host'] = request.form.get("db_host")
        db_details['user'] = request.form.get("db_user")
        db_details['password'] = request.form.get("db_password")
        mongo_db = request.form.get("mongo_db", "")
        mongo_collection = request.form.get("mongo_collection", "")
        mongo_document_str = request.form.get("mongo_document", "").strip()
        mongo_delete_filter_str = request.form.get("mongo_delete_filter", "").strip()

        try:
            if db_type == "mysql":
                sql_query = generate_sql(query, db_type)
                print(f"Generated SQL query for MySQL:\n{sql_query}\n")
                conn = mysql.connector.connect(
                    host=db_details['host'],
                    user=db_details['user'],
                    password=db_details['password']
                )
                cursor = conn.cursor()
                cursor.execute(sql_query)
                if cursor.description:
                    columns = [desc[0] for desc in cursor.description]
                    rows = cursor.fetchall()
                    result.append(columns)
                    result.extend(rows)
                else:
                    conn.commit()
                    result.append(["Query executed successfully, no results returned."])
                cursor.close()
                conn.close()

            elif db_type == "postgresql":
                sql_query = generate_sql(query, db_type)
                print(f"Generated SQL query for PostgreSQL:\n{sql_query}\n")
                conn = psycopg2.connect(
                    host=db_details['host'],
                    user=db_details['user'],
                    password=db_details['password']
                )
                cursor = conn.cursor()
                cursor.execute(sql_query)
                if cursor.description:
                    columns = [desc[0] for desc in cursor.description]
                    rows = cursor.fetchall()
                    result.append(columns)
                    result.extend(rows)
                else:
                    conn.commit()
                    result.append(["Query executed successfully, no results returned."])
                cursor.close()
                conn.close()

            elif db_type == "mongodb":
                mongo_uri = f"mongodb+srv://{db_details['user']}:{db_details['password']}@{db_details['host']}"
                client = MongoClient(mongo_uri)
                db = client[mongo_db]

                result.append(["Collection", "Document Count"])
                for coll_name in db.list_collection_names():
                    count = db[coll_name].count_documents({})
                    result.append([coll_name, count])

                mongo_generated_query = ""
                for coll_name in db.list_collection_names():
                    mongo_generated_query += f"db.{coll_name}.find({{}});\n"

                # INSERT document if provided
                if mongo_collection and mongo_document_str:
                    try:
                        collection = db[mongo_collection]
                        document = json.loads(mongo_document_str)
                        insert_result = collection.insert_one(document)
                        result.insert(0, [f"Inserted document with _id: {insert_result.inserted_id}"])
                    except json.JSONDecodeError:
                        error = "Invalid JSON format for insert document."
                    except Exception as e:
                        error = f"Error inserting document: {e}"

                # DELETE documents if filter provided
                if mongo_collection and mongo_delete_filter_str:
                    try:
                        collection = db[mongo_collection]
                        delete_filter = json.loads(mongo_delete_filter_str)
                        delete_result = collection.delete_many(delete_filter)
                        result.insert(0, [f"Deleted {delete_result.deleted_count} documents from {mongo_collection}"])
                    except json.JSONDecodeError:
                        error = "Invalid JSON format for delete filter."
                    except Exception as e:
                        error = f"Error deleting documents: {e}"

                print(f"Generated MongoDB queries:\n{mongo_generated_query}")
                client.close()

            else:
                raise Exception(f"Unsupported DB type: {db_type}")

        except Exception as e:
            if not error:
                error = f"Error: {e}"

    return render_template(
        "index.html",
        query=query,
        sql_query=sql_query,
        mongo_generated_query=mongo_generated_query,
        result=result,
        error=error,
        db_type=db_type,
        db_details=db_details,
        mongo_db=mongo_db,
        mongo_collection=mongo_collection,
        mongo_document=mongo_document_str,
        mongo_delete_filter=mongo_delete_filter_str,
    )

if __name__ == "__main__":
    app.run(debug=True)