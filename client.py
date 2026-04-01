import pika
import pickle
import os
import threading
from Cryptodome.PublicKey import RSA
from crypto_funcs import (
    generate_user_keys, 
    encrypt_registration_packet, 
    sign_data, 
    hybrid_encrypt,
    hybrid_decrypt,
    verify_data
)
from CH9_HeaderFile import print_msg, screen_clear

message_history = []

def load_or_generate_identity():
    temp_name = input("Dwse to username soy: ")
    filename = f"{temp_name}_identity.bin"
    
    if os.path.exists(filename):
        with open(filename, "rb") as f:
            stored_data = pickle.load(f)
            key_bytes, myName, myQueue = stored_data
            key_pair = RSA.import_key(key_bytes)
            return key_pair, myName, myQueue
    else:
        key_pair, myName, myQueue = generate_user_keys()
        key_bytes = key_pair.export_key()
        identity_data = (key_bytes, myName, myQueue)
        with open(filename, "wb") as f:
            pickle.dump(identity_data, f)
        return key_pair, myName, myQueue

def load_contacts():
    global usersDict
    filename = f"{myName}_contacts.bin"
    if os.path.exists(filename):
        try:
            with open(filename, "rb") as f:
                usersDict = pickle.load(f)
        except:
            usersDict = {}


key_pair, myName, myQueue = load_or_generate_identity()
myPK = key_pair.publickey().export_key()
load_contacts()

def safe_publish(routing_key, body):
    try:
        temp_conn = pika.BlockingConnection(pika.ConnectionParameters('localhost'))
        temp_channel = temp_conn.channel()
        temp_channel.basic_publish(exchange='', routing_key=routing_key, body=body)
        temp_conn.close()
    except Exception as e:
        message_history.append(f"[ERROR] Publish failed: {e}")
        refresh_ui()

def refresh_ui():
    screen_clear()
    print("=== MESSAGE HISTORY ===")
    for msg in message_history:
        print(msg)
    print("=======================")
    print("\n--- myChat MENU ---")
    print("1. Register to Service")
    print("2. 1-1 Messaging (Send Msg / Request PK)")
    print("3. Announcements (Subscribe / Post)")
    print("4. Multicast (evenGroup / oddGroup)")
    print("0. Exit")
    print("\nEpilogh: ", end="", flush=True)

def update_local_directory(data):
    global usersDict
    status = data.get("status")
    msg = ""
    if status == "SUCCESS":
        usersDict = data.get("directory", {})
        msg = f"[SYSTEM] Egine h eggrafh! Total users: {len(usersDict)}"
    elif status == "ALREADY_REGISTERED":
        msg = f"[SYSTEM] Prosoxh: {data.get('message')}"
    elif data.get("type") == "PK_RESPONSE":
        user = data.get("user")
        usersDict[user] = data.get("info")
        msg = f"[SYSTEM] Elava to PK gia ton {user}"
    
    if msg:
        with open(f"{myName}_contacts.bin", "wb") as f:
            pickle.dump(usersDict, f)
        message_history.append(msg)
        refresh_ui()

def handle_incoming_message(data):
    senderName = data["from"]
    msgTheme = data["theme"]
    payload = data["payload"]
    msg_type = data.get("type", "PRIVATE")
    inner_data = None
    try:
        decrypted_bytes = hybrid_decrypt(payload, key_pair)
        inner_data = pickle.loads(decrypted_bytes)
    except Exception:
        try:
            inner_data = pickle.loads(payload)
        except:
            message_history.append(f"[ERROR] Adynamia anagnwsis minimatos apo {senderName}")
            refresh_ui()
            return
    msgBody = inner_data.get("content", b"No Content")
    signature = inner_data.get("sig")
    final_msg = ""
    if senderName in usersDict:
        if verify_data(msgBody, signature, usersDict[senderName][0]):
            final_msg = f"[{msg_type}] Apo {senderName} ({msgTheme}): {msgBody.decode()}"
            if inner_data.get("ack_requested"):
                send_ack(senderName, msgTheme)
        else:
            final_msg = f"[ERROR] H ypografi apo {senderName} APETYXE!"
    else:
        final_msg = f"[{msg_type}] Apo {senderName} ({msgTheme}): {msgBody.decode()} (No PK Verification)"
    message_history.append(final_msg)
    refresh_ui()

def send_ack(senderName, msgTheme):
    ack_text = f"ACK: Elava to minima gia: {msgTheme}"
    one_to_one_message_known(senderName, "ACK_CONFIRMATION", ack_text, False)

def main_callback(ch, method, properties, body):
    try:
        data = pickle.loads(body)
        if "status" in data or "type" in data:
            if data.get("type") == "PRIVATE" or "from" in data:
                handle_incoming_message(data)
            else:
                update_local_directory(data)
        elif "from" in data:
            handle_incoming_message(data)
    except:
        pass

def register_apply():
    with open("broker_pub.pem", "rb") as f:
        msgBrokerPK = f.read()
    packet = encrypt_registration_packet([myName, myPK, myQueue], msgBrokerPK)
    safe_publish('registration_queue', packet)

def one_to_one_message_known(receiverName, msgTheme, msgBody, request_ack=True):
    with open("broker_pub.pem", "rb") as f:
        msgBrokerPK = f.read()
    sig = sign_data(msgBody.encode(), key_pair)
    inner = pickle.dumps({"content": msgBody.encode(), "sig": sig, "ack_requested": request_ack})
    recipient_pk = usersDict[receiverName][0]
    enc_body = hybrid_encrypt(inner, recipient_pk)
    packet = encrypt_registration_packet([myName, receiverName, msgTheme, enc_body], msgBrokerPK)
    safe_publish('msg_handler_queue', packet)

def one_to_one_unknown(receiverName):
    with open("broker_pub.pem", "rb") as f:
        msgBrokerPK = f.read()
    packet = encrypt_registration_packet([myName, receiverName, "PK_REQUEST", None], msgBrokerPK)
    safe_publish('msg_handler_queue', packet)

def desired_topic(topic, is_p):
    exchange_name = 'persistent_announcements' if is_p else 'transient_announcements'
    temp_conn = pika.BlockingConnection(pika.ConnectionParameters('localhost'))
    temp_channel = temp_conn.channel()
    temp_channel.queue_bind(exchange=exchange_name, queue=myQueue, routing_key=topic)
    temp_conn.close()
    message_history.append(f"[SYSTEM] Egines subscribe sto {topic}")
    refresh_ui()

def announce_topic(topic, msg, is_p):
    with open("broker_pub.pem", "rb") as f:
        msgBrokerPK = f.read()
    sig = sign_data(msg.encode(), key_pair)
    inner = pickle.dumps({"content": msg.encode(), "sig": sig, "ack_requested": False})
    theme = "ANNOUNCE_P" if is_p else "ANNOUNCE_T"
    packet = encrypt_registration_packet([myName, topic, theme, inner], msgBrokerPK)
    safe_publish('msg_handler_queue', packet)

def group_announce(target_group, theme, msg):
    with open("broker_pub.pem", "rb") as f:
        msgBrokerPK = f.read()
    sig = sign_data(msg.encode(), key_pair)
    inner = pickle.dumps({"content": msg.encode(), "sig": sig, "ack_requested": False})
    packet = encrypt_registration_packet([myName, target_group, theme, inner], msgBrokerPK)
    safe_publish('msg_handler_queue', packet)

def start_consuming():
    conn = pika.BlockingConnection(pika.ConnectionParameters('localhost'))
    ch = conn.channel()
    ch.queue_declare(queue=myQueue, durable=True)
    ch.basic_consume(queue=myQueue, on_message_callback=main_callback, auto_ack=True)
    ch.start_consuming()

def menu():
    refresh_ui()
    while True:
        choice = input()
        if choice == "1":
            register_apply()
        elif choice == "2":
            print("a. Send Message | b. Request PK")
            sub = input("Dialekse: ")
            if sub == "a":
                target = input("Recipient: ")
                if target in usersDict:
                    one_to_one_message_known(target, input("Theme: "), input("Msg: "))
                else:
                    print("Agnowstos paraliptis. Kane prwta Request PK.")
            elif sub == "b":
                one_to_one_unknown(input("Who: "))
        elif choice == "3":
            print("a. Subscribe to Topic | b. Post Transient | c. Post Persistent")
            sub = input("Dialekse: ")
            if sub == "a":
                t = input("Topic name: ")
                p = input("Persistent (y/n): ").lower() == 'y'
                desired_topic(t, p)
            elif sub == "b" or sub == "c":
                announce_topic(input("Topic: "), input("Msg: "), sub == "c")
        elif choice == "4":
            print("a. Transient evenGroup | b. Persistent oddGroup")
            sub = input("Dialekse: ")
            target = "evenGroup" if sub == "a" else "oddGroup"
            group_announce(target, input("Theme: "), input("Msg: "))
        elif choice == "0":
            os._exit(0)
        refresh_ui()

threading.Thread(target=start_consuming, daemon=True).start()
menu()