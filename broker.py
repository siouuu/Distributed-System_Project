import pika
import pickle
import os
from crypto_funcs import (
    generate_broker_keys, 
    load_encrypted_key, 
    decrypt_registration_packet,
    hybrid_encrypt
)
from CH9_HeaderFile import bcolors, print_msg, screen_clear
from Cryptodome.PublicKey import RSA

screen_clear()

BROKER_PASS = "sioy_the_broker"
DB_FILE = "users_dic.bin"

if not os.path.exists("broker_pub.pem"):
    msgBrokerPK, encrypted_msgBrokerSK = generate_broker_keys(BROKER_PASS)
    with open("broker_pub.pem", "wb") as f:
        f.write(msgBrokerPK)
    with open("broker_priv.bin", "wb") as f:
        f.write(encrypted_msgBrokerSK)
else:
    with open("broker_pub.pem", "rb") as f:
        msgBrokerPK = f.read()
    with open("broker_priv.bin", "rb") as f:
        encrypted_msgBrokerSK = f.read()

msgBrokerSK = load_encrypted_key(encrypted_msgBrokerSK, BROKER_PASS)

if os.path.exists(DB_FILE):
    with open(DB_FILE, "rb") as f:
        publicKeysDict = pickle.load(f)
else:
    publicKeysDict = {}

connection = pika.BlockingConnection(pika.ConnectionParameters('localhost'))
channel = connection.channel()

channel.exchange_declare(exchange='evenGroup', exchange_type='fanout')
channel.exchange_declare(exchange='oddGroup', exchange_type='fanout')
channel.exchange_declare(exchange='transient_announcements', exchange_type='topic')
channel.exchange_declare(exchange='persistent_announcements', exchange_type='topic')

channel.queue_declare(queue='registration_queue', durable=True)
channel.queue_declare(queue='msg_handler_queue', durable=True)

def send_rejection(senderName, reason):
    if senderName in publicKeysDict:
        senderPK, senderQueue = publicKeysDict[senderName]
        rejection_data = pickle.dumps({"status": "REJECTED", "reason": reason})
        encrypted_rejection = hybrid_encrypt(rejection_data, senderPK)
        channel.basic_publish(exchange='', routing_key=senderQueue, body=encrypted_rejection)

def handle_registration(ch, method, properties, body):
    try:
        reg_packet = decrypt_registration_packet(body, msgBrokerSK)
        userName, userPublicKey, userQueue = reg_packet
        
        if userName not in publicKeysDict:
            publicKeysDict[userName] = (userPublicKey, userQueue)
            with open(DB_FILE, "wb") as f:
                pickle.dump(publicKeysDict, f)
            
            parity_val = int(userName, 16)
            target_group = "evenGroup" if parity_val % 2 == 0 else "oddGroup"
            ch.queue_bind(exchange=target_group, queue=userQueue)
            
            print_msg("SERVER", f"Registered {userName} in {target_group}")
            response = {"status": "SUCCESS", "group": target_group, "directory": publicKeysDict}
            ch.basic_publish(exchange='', routing_key=userQueue, body=pickle.dumps(response))
        else:
            print_msg("SERVER", f"User {userName} is already registered.")
            response = {"status": "ALREADY_REGISTERED", "message": "Eisai hdh eggegrammenos sto systhma."}
            ch.basic_publish(exchange='', routing_key=userQueue, body=pickle.dumps(response))
            
    except Exception as e:
        print_msg("ERROR", f"Reg Error: {e}")

def handle_messages(ch, method, properties, body):
    try:
        packet = decrypt_registration_packet(body, msgBrokerSK)
        sender, receiver, theme, encBody = packet
        if sender not in publicKeysDict: return

        if theme == "PK_REQUEST":
            if receiver in publicKeysDict:
                res = {"type": "PK_RESPONSE", "user": receiver, "info": publicKeysDict[receiver]}
                ch.basic_publish(exchange='', routing_key=publicKeysDict[sender][1], body=pickle.dumps(res))
        
        elif theme == "ANNOUNCE_T":
            payload = {"from": sender, "theme": receiver, "payload": encBody, "type": "TRANSIENT ANN"}
            ch.basic_publish(exchange='transient_announcements', routing_key=receiver, body=pickle.dumps(payload),
                             properties=pika.BasicProperties(expiration='120000'))
        
        elif theme == "ANNOUNCE_P":
            payload = {"from": sender, "theme": receiver, "payload": encBody, "type": "PERSISTENT ANN"}
            ch.basic_publish(exchange='persistent_announcements', routing_key=receiver, body=pickle.dumps(payload))
            
        elif receiver == "evenGroup":
            payload = {"from": sender, "theme": theme, "payload": encBody, "type": "TRANSIENT MULTI"}
            ch.basic_publish(exchange='evenGroup', routing_key='', body=pickle.dumps(payload),
                             properties=pika.BasicProperties(expiration='120000'))
            
        elif receiver == "oddGroup":
            payload = {"from": sender, "theme": theme, "payload": encBody, "type": "PERSISTENT MULTI"}
            ch.basic_publish(exchange='oddGroup', routing_key='', body=pickle.dumps(payload))
            
        else:
            if receiver in publicKeysDict:
                fwd = {"from": sender, "theme": theme, "payload": encBody, "type": "PRIVATE"}
                ch.basic_publish(exchange='', routing_key=publicKeysDict[receiver][1], body=pickle.dumps(fwd))
            else:
                send_rejection(sender, f"User {receiver} not found.")
    except Exception as e:
        print_msg("ERROR", f"Msg Error: {e}")

channel.basic_consume(queue='registration_queue', on_message_callback=handle_registration, auto_ack=True)
channel.basic_consume(queue='msg_handler_queue', on_message_callback=handle_messages, auto_ack=True)
print_msg("SERVER", "Broker active.")
channel.start_consuming()