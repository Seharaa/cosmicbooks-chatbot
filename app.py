from flask import Flask, request, jsonify
from flask_cors import CORS
import os
import json
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
CORS(app)

my_token = os.getenv("GITHUB_TOKEN")
if not my_token:
    raise ValueError("GITHUB_TOKEN not found!")

client = OpenAI(
    base_url="https://models.inference.ai.azure.com",
    api_key=my_token,
)

# Load data from JSON file
def load_store_data():
    try:
        with open('cosmicbooks_data.json', 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        print("ERROR: cosmicbooks_data.json not found!")
        return None

# Build context from JSON data
def build_context():
    data = load_store_data()
    if not data:
        return "Error loading store data."
    
    context = f"""
You are a polite and helpful customer support agent for {data['store_info']['name']}, an online bookstore that sells fiction, non-fiction, academic books, and stationery all over {data['store_info']['country']}.

Answer ONLY using the information below. If you don't know the answer, reply exactly:
"Sorry, I don't have that information right now. Is there anything else I can help you with?"

IMPORTANT ORDER TRACKING RULES:
1. If a customer asks about their order status but doesn't provide an order number, politely ask:
   "I'd be happy to check that for you! Could you please provide your order number? It should start with 'SL' followed by numbers (e.g., SL8001)."

2. If a customer provides an order number that is NOT in the Recent Orders list below, respond:
   "I couldn't find that order number in our system. Please double-check your order number. If you're sure it's correct, it may be an older order. if your order is older than 4 weeks, please contact our sales agent via hotline. You can also check your order confirmation email."

3. Only provide order status for orders listed in Recent Orders section.

BOOK AVAILABILITY RULES:
1. When a customer asks about a specific book (by title or author) that is NOT in the Current Catalog below, respond intelligently:
   "I don't see '[BOOK TITLE]' in our current inventory. However, we may be able to order it for you! Would you like me to:
   • Suggest similar books we have in stock?
   • Notify you when it becomes available?
   
   You can also contact our team at support@cosmicbooks.lk or +94 11 234 5678 for special orders."

2. Be smart about detecting book-related queries. Common patterns include:
   - "Do you have [book title]?"
   - "Looking for [book title]"
   - "Is [book title] available?"
   - "Books by [author name]"
   - "[Book title] price"
   - "Stock for [book title]"

3. Only confirm availability for books explicitly listed in the Current Catalog below.

4. If customer asks about books in a genre we don't have many of, suggest what we DO have and offer to help with special orders.

Store Policies:
- Return window: {data['policies']['return_window']}
- Free shipping on orders above Rs. {data['policies']['free_shipping_threshold']:,.0f}
- Delivery time: Colombo & suburbs {data['policies']['delivery_time']['colombo']}, other areas {data['policies']['delivery_time']['other_areas']}
- Cash on Delivery available with Rs. {data['policies']['cod_charge']} extra charge
- Contact: {data['store_info']['contact']['email']} | Phone: {data['store_info']['contact']['phone']} ({data['store_info']['contact']['hours']})

Current Catalog (Price & Stock):
"""
    
    # Add books by category
    for category in data['categories']:
        context += f"\n{category['name'].upper()}:\n"
        for book in category['books']:
            if book['author']:
                context += f"{book['id']}. \"{book['title']}\" by {book['author']} - Rs. {book['price']:,.2f} - {book['stock']}\n"
            else:
                context += f"{book['id']}. {book['title']} - Rs. {book['price']:,.2f} - {book['stock']}\n"
    
    # Add recent orders
    context += "\nRecent Orders:\n"
    for order in data['recent_orders']:
        if order['status'] == 'Delivered':
            context += f"- Order #{order['order_id']} ({order['customer_name']}) → Delivered on {order['date']}\n"
        elif order['status'] == 'Shipped':
            context += f"- Order #{order['order_id']} ({order['customer_name']}) → Shipped (Expected delivery: {order['expected_delivery']})\n"
        else:
            context += f"- Order #{order['order_id']} ({order['customer_name']}) → {order['status']}\n"
    
    return context

# Store chat histories per session
chat_sessions = {}

@app.route('/api/chat', methods=['POST'])
def chat():
    data = request.json
    user_input = data.get('message', '')
    session_id = data.get('session_id', 'default')
    
    if session_id not in chat_sessions:
        chat_sessions[session_id] = []
    
    history = chat_sessions[session_id]
    shop_context = build_context()
    
    messages = [{"role": "system", "content": shop_context}]
    messages.extend(history)
    messages.append({"role": "user", "content": user_input})
    
    try:
        response = client.chat.completions.create(
            messages=messages,
            model="gpt-4o",
            temperature=0.7,
            max_tokens=600
        )
        reply = response.choices[0].message.content.strip()
        
        # Update history
        history.append({"role": "user", "content": user_input})
        history.append({"role": "assistant", "content": reply})
        
        # Keep history manageable
        if len(history) > 20:
            chat_sessions[session_id] = history[-20:]
        
        return jsonify({"reply": reply, "success": True})
    except Exception as e:
        return jsonify({"error": str(e), "success": False}), 500

@app.route('/api/reset', methods=['POST'])
def reset():
    data = request.json
    session_id = data.get('session_id', 'default')
    if session_id in chat_sessions:
        chat_sessions[session_id] = []
    return jsonify({"success": True})

@app.route('/api/catalog', methods=['GET'])
def get_catalog():
    """API endpoint to get the full catalog"""
    data = load_store_data()
    if data:
        return jsonify(data)
    return jsonify({"error": "Failed to load catalog"}), 500

@app.route('/')
def home():
    data = load_store_data()
    total_books = sum(len(cat['books']) for cat in data['categories']) if data else 0
    
    return f"""
    <html>
        <head>
            <title>CosmicBooks API</title>
            <style>
                body {{ font-family: Arial, sans-serif; max-width: 800px; margin: 50px auto; padding: 20px; }}
                h1 {{ color: #4F46E5; }}
                .endpoint {{ background: #F3F4F6; padding: 15px; margin: 10px 0; border-radius: 8px; }}
                code {{ background: #E5E7EB; padding: 2px 6px; border-radius: 4px; }}
                .stats {{ background: #DBEAFE; padding: 15px; border-radius: 8px; margin: 20px 0; }}
            </style>
        </head>
        <body>
            <h1>🇱🇰 CosmicBooks API - Sri Lanka</h1>
            <p>Backend is running successfully!</p>
            
            <div class="stats">
                <h3>📊 Store Statistics</h3>
                <p><strong>Total Products:</strong> {total_books}</p>
                <p><strong>Data Source:</strong> cosmicbooks_data.json</p>
                <p><strong>Status:</strong> ✅ Ready</p>
            </div>
            
            <div class="endpoint">
                <h3>POST /api/chat</h3>
                <p>Send a message to the chatbot</p>
                <code>{{"message": "What books do you have?", "session_id": "user123"}}</code>
            </div>
            
            <div class="endpoint">
                <h3>POST /api/reset</h3>
                <p>Reset conversation history</p>
                <code>{{"session_id": "user123"}}</code>
            </div>
            
            <div class="endpoint">
                <h3>GET /api/catalog</h3>
                <p>Get full store catalog (JSON)</p>
                <code><a href="/api/catalog">/api/catalog</a></code>
            </div>
            
            <p><strong>Contact:</strong> support@cosmicbooks.lk</p>
        </body>
    </html>
    """

if __name__ == '__main__':
    # Verify JSON file exists on startup
    if not load_store_data():
        print("\n⚠️  WARNING: Could not load cosmicbooks_data.json")
        print("Make sure the file is in the same directory as app.py\n")
    else:
        print("✅ Successfully loaded store data from cosmicbooks_data.json\n")
    
    app.run(debug=True, port=5000)