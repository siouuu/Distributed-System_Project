import pickle
from Cryptodome.PublicKey import RSA
from Cryptodome.Hash import TupleHash128, SHA256
from Cryptodome.Cipher import AES, PKCS1_OAEP
from Cryptodome.Random import get_random_bytes
from Cryptodome.Signature import pss

def generate_broker_keys(passphrase):
    key_pair = RSA.generate(2048)
    msgBrokerPK = key_pair.publickey().export_key()
    encrypted_msgBrokerSK = key_pair.export_key(
        passphrase=passphrase, 
        pkcs=8, 
        protection="scryptAndAES128-CBC",
        prot_params={'iteration_count': 131072}
    )
    return msgBrokerPK, encrypted_msgBrokerSK

def load_encrypted_key(encrypted_key_bytes, passphrase):
    return RSA.import_key(encrypted_key_bytes, passphrase=passphrase)

def generate_user_keys():
    user_key_pair = RSA.generate(2048)
    user_pub_key = user_key_pair.publickey().export_key()
    user_priv_key = user_key_pair.export_key()
    
    name_hash = TupleHash128.new(digest_bytes=8)
    name_hash.update(user_pub_key)
    myName = name_hash.hexdigest()
    
    queue_hash = TupleHash128.new(digest_bytes=32)
    queue_hash.update(user_priv_key)
    myQueue = queue_hash.hexdigest()
    
    return user_key_pair, myName, myQueue

def encrypt_registration_packet(data_tuple, broker_public_key_pem):
    serialized_data = pickle.dumps(data_tuple)
    
    recipient_key = RSA.import_key(broker_public_key_pem)
    session_key = get_random_bytes(16)
    
    cipher_rsa = PKCS1_OAEP.new(recipient_key)
    enc_session_key = cipher_rsa.encrypt(session_key)
    
    cipher_aes = AES.new(session_key, AES.MODE_EAX)
    ciphertext, tag = cipher_aes.encrypt_and_digest(serialized_data)
    
    packet_bundle = {
        "enc_session_key": enc_session_key,
        "nonce": cipher_aes.nonce,
        "tag": tag,
        "ciphertext": ciphertext
    }
    return pickle.dumps(packet_bundle)

def decrypt_registration_packet(encrypted_bundle_pickle, broker_private_key_obj):
    bundle = pickle.loads(encrypted_bundle_pickle)
    
    cipher_rsa = PKCS1_OAEP.new(broker_private_key_obj)
    session_key = cipher_rsa.decrypt(bundle["enc_session_key"])
    
    cipher_aes = AES.new(session_key, AES.MODE_EAX, bundle["nonce"])
    decrypted_serialized = cipher_aes.decrypt_and_verify(bundle["ciphertext"], bundle["tag"])
    
    return pickle.loads(decrypted_serialized)

def sign_data(data_bytes, private_key_obj):
    h = SHA256.new(data_bytes)
    return pss.new(private_key_obj).sign(h)

def verify_data(data_bytes, signature, public_key_pem):
    pub_key = RSA.import_key(public_key_pem)
    h = SHA256.new(data_bytes)
    verifier = pss.new(pub_key)
    try:
        verifier.verify(h, signature)
        return True
    except (ValueError, TypeError):
        return False

def hybrid_encrypt(message_bytes, recipient_public_key_pem):
    recipient_key = RSA.import_key(recipient_public_key_pem)
    session_key = get_random_bytes(16)
    
    cipher_rsa = PKCS1_OAEP.new(recipient_key)
    enc_session_key = cipher_rsa.encrypt(session_key)
    
    cipher_aes = AES.new(session_key, AES.MODE_EAX)
    ciphertext, tag = cipher_aes.encrypt_and_digest(message_bytes)
    
    bundle = {
        "enc_session_key": enc_session_key,
        "nonce": cipher_aes.nonce,
        "tag": tag,
        "ciphertext": ciphertext
    }
    return pickle.dumps(bundle)

def hybrid_decrypt(encrypted_bundle_pickle, recipient_private_key_obj):
    bundle = pickle.loads(encrypted_bundle_pickle)
    
    cipher_rsa = PKCS1_OAEP.new(recipient_private_key_obj)
    session_key = cipher_rsa.decrypt(bundle["enc_session_key"])
    
    cipher_aes = AES.new(session_key, AES.MODE_EAX, bundle["nonce"])
    return cipher_aes.decrypt_and_verify(bundle["ciphertext"], bundle["tag"])