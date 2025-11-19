"""
Angel One API Configuration
Your credentials are configured and ready to use!
"""

# Angel One API Credentials - FULLY CONFIGURED ✅
ANGEL_ONE_CONFIG = {
    # Your API Key from Angel One Developer Portal
    'api_key': 'nRjLAzsp',
    
    # Your Client ID (User ID)
    'client_id': 'AACA28172',
    
    # Your Password/PIN - CONFIGURED ✅
    'password': '1993',
    
    # TOTP Token (for 2FA authentication)
    'totp_token': 'XD2HSI5S6A7OIDGSP5LTQYMD5U',
    
    # Secret Key
    'secret_key': 'd99183a0-955b-4156-8f10-e8d6507038e4'
}

# Server Configuration
SERVER_CONFIG = {
    'host': '0.0.0.0',
    'port': 5000,
    'debug': True
}

# Performance Settings
PERFORMANCE_CONFIG = {
    'batch_size': 50,  # Process 50 stocks at a time
    'max_workers': 10,  # Use 10 parallel threads
    'timeout': 30  # API timeout in seconds
}
