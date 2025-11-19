"""
NSE Volume Burst Screener - Python Backend
Angel One API Integration with Ultra-Fast Parallel Processing
"""

from flask import Flask, jsonify, request
from flask_cors import CORS
from SmartApi import SmartConnect
import pandas as pd
import asyncio
import aiohttp
from datetime import datetime, timedelta
import logging
from concurrent.futures import ThreadPoolExecutor
import time
import pyotp

# Import configuration
from config import ANGEL_ONE_CONFIG, SERVER_CONFIG, PERFORMANCE_CONFIG

# Initialize Flask app
app = Flask(__name__)
CORS(app)  # Enable CORS for HTML frontend

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Global variables
smart_api = None
auth_token = None
feed_token = None


def initialize_angel_one():
    """Initialize Angel One SmartAPI connection with TOTP"""
    global smart_api, auth_token, feed_token
    
    try:
        logger.info("🔌 Connecting to Angel One API...")
        smart_api = SmartConnect(api_key=ANGEL_ONE_CONFIG['api_key'])
        
        # Generate TOTP if token is provided
        totp_code = None
        if ANGEL_ONE_CONFIG.get('totp_token'):
            totp = pyotp.TOTP(ANGEL_ONE_CONFIG['totp_token'])
            totp_code = totp.now()
            logger.info(f"🔐 Generated TOTP: {totp_code}")
        
        # Login with TOTP
        data = smart_api.generateSession(
            ANGEL_ONE_CONFIG['client_id'],
            ANGEL_ONE_CONFIG['password'],
            totp_code
        )
        
        if data['status']:
            auth_token = data['data']['jwtToken']
            feed_token = smart_api.getfeedToken()
            refresh_token = data['data']['refreshToken']
            
            logger.info("✅ Angel One API connected successfully!")
            logger.info(f"📊 Client ID: {ANGEL_ONE_CONFIG['client_id']}")
            logger.info(f"🔑 Auth Token: {auth_token[:20]}...")
            return True
        else:
            logger.error(f"❌ Login failed: {data}")
            return False
            
    except Exception as e:
        logger.error(f"❌ Angel One initialization error: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


async def fetch_candle_data_async(symbol, token, session):
    """Fetch candle data for a single symbol asynchronously"""
    try:
        # Calculate date range
        to_date = datetime.now().strftime("%Y-%m-%d %H:%M")
        from_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M")
        
        # Prepare request
        params = {
            "exchange": "NSE",
            "symboltoken": token,
            "interval": "ONE_DAY",
            "fromdate": from_date,
            "todate": to_date
        }
        
        # Use SmartAPI's historical API
        historic_data = smart_api.getCandleData(params)
        
        if historic_data and historic_data['status']:
            candles = historic_data['data']
            return symbol, candles
        else:
            return symbol, None
            
    except Exception as e:
        logger.error(f"Error fetching {symbol}: {e}")
        return symbol, None


def calculate_sma(volumes, period=20):
    """Calculate Simple Moving Average"""
    if len(volumes) < period:
        return None
    return sum(volumes[-period:]) / period


def calculate_ema(prices, period):
    """Calculate Exponential Moving Average"""
    if len(prices) < period:
        return None
    
    df = pd.DataFrame({'price': prices})
    ema = df['price'].ewm(span=period, adjust=False).mean()
    return ema.iloc[-1]


def check_ema_stack(prices, ema_periods=[10, 20, 30, 144]):
    """Check if EMAs are in proper stack (short > long)"""
    if len(prices) < max(ema_periods):
        return False
    
    emas = []
    for period in ema_periods:
        ema_val = calculate_ema(prices, period)
        if ema_val is None:
            return False
        emas.append(ema_val)
    
    # Check if in descending order (shorter EMA > longer EMA)
    for i in range(len(emas) - 1):
        if emas[i] <= emas[i + 1]:
            return False
    
    return True


def process_symbol_data(symbol, candles, company_name=""):
    """Process candle data and calculate all metrics"""
    try:
        if not candles or len(candles) < 21:
            return None
        
        # Extract OHLCV data
        # Angel One candle format: [timestamp, open, high, low, close, volume]
        closes = [c[4] for c in candles]
        opens = [c[1] for c in candles]
        highs = [c[2] for c in candles]
        lows = [c[3] for c in candles]
        volumes = [c[5] for c in candles]
        
        # Today's data (last candle)
        today_open = opens[-1]
        today_high = highs[-1]
        today_low = lows[-1]
        today_close = closes[-1]
        today_volume = volumes[-1]
        
        # Yesterday's close
        yesterday_close = closes[-2]
        
        # Calculate Gap %
        gap = ((today_open - yesterday_close) / yesterday_close) * 100
        
        # Calculate Price Change %
        price_change_pct = ((today_close - yesterday_close) / yesterday_close) * 100
        
        # Calculate 20-day SMA of volume
        sma_20 = calculate_sma(volumes[:-1], 20)  # Exclude today
        
        if sma_20 is None or sma_20 == 0:
            return None
        
        # Calculate Volume Gain %
        volume_gain = ((today_volume - sma_20) / sma_20) * 100
        
        # Check if Open = Low
        open_equals_low = abs(today_open - today_low) < (today_close * 0.001)  # Within 0.1%
        
        # Check EMA Stack
        ema_stack = check_ema_stack(closes)
        
        result = {
            'symbol': symbol,
            'name': company_name,
            'price': today_close,
            'gap': gap,
            'pricePct': price_change_pct,
            'todayVolume': today_volume,
            'smaGain': volume_gain,
            'openEqualsLow': open_equals_low,
            'emaStack': ema_stack
        }
        
        return result
        
    except Exception as e:
        logger.error(f"Error processing {symbol}: {e}")
        return None


def fetch_and_process_batch(symbols_batch):
    """Process a batch of symbols in parallel"""
    results = []
    
    for symbol_data in symbols_batch:
        symbol = symbol_data['symbol']
        token = symbol_data['token']
        name = symbol_data['name']
        
        try:
            # Fetch candles
            _, candles = asyncio.run(
                fetch_candle_data_async(symbol, token, None)
            )
            
            if candles:
                result = process_symbol_data(symbol, candles, name)
                if result:
                    results.append(result)
                    
        except Exception as e:
            logger.error(f"Batch processing error for {symbol}: {e}")
            continue
    
    return results


@app.route('/api/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'api_connected': smart_api is not None,
        'timestamp': datetime.now().isoformat()
    })


@app.route('/api/scan', methods=['POST'])
def scan_stocks():
    """Main endpoint to scan all stocks with parallel processing"""
    try:
        start_time = time.time()
        
        # Get symbols from request
        data = request.get_json()
        symbols_data = data.get('symbols', [])
        
        if not symbols_data:
            return jsonify({
                'success': False,
                'error': 'No symbols provided'
            }), 400
        
        logger.info(f"🔍 Scanning {len(symbols_data)} stocks...")
        
        # Split into batches for parallel processing
        BATCH_SIZE = PERFORMANCE_CONFIG['batch_size']
        batches = [
            symbols_data[i:i + BATCH_SIZE] 
            for i in range(0, len(symbols_data), BATCH_SIZE)
        ]
        
        # Process batches in parallel using ThreadPoolExecutor
        all_results = []
        with ThreadPoolExecutor(max_workers=PERFORMANCE_CONFIG['max_workers']) as executor:
            batch_results = executor.map(fetch_and_process_batch, batches)
            for batch_result in batch_results:
                all_results.extend(batch_result)
        
        elapsed_time = time.time() - start_time
        
        logger.info(f"✅ Scanned {len(all_results)} stocks in {elapsed_time:.2f} seconds")
        
        return jsonify({
            'success': True,
            'results': all_results,
            'total_scanned': len(all_results),
            'total_symbols': len(symbols_data),
            'elapsed_time': round(elapsed_time, 2)
        })
        
    except Exception as e:
        logger.error(f"❌ Scan error: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@app.route('/api/login', methods=['POST'])
def login():
    """Login to Angel One API"""
    try:
        data = request.get_json()
        
        # Update config with provided credentials if any
        if 'api_key' in data:
            ANGEL_ONE_CONFIG['api_key'] = data['api_key']
        if 'client_id' in data:
            ANGEL_ONE_CONFIG['client_id'] = data['client_id']
        if 'password' in data:
            ANGEL_ONE_CONFIG['password'] = data['password']
        
        success = initialize_angel_one()
        
        if success:
            return jsonify({
                'success': True,
                'message': 'Connected to Angel One API',
                'client_id': ANGEL_ONE_CONFIG['client_id']
            })
        else:
            return jsonify({
                'success': False,
                'error': 'Login failed'
            }), 401
            
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


if __name__ == '__main__':
    print("=" * 60)
    print("🚀 NSE Volume Burst Screener - Python Backend")
    print("=" * 60)
    print(f"\n📡 Starting server on http://localhost:{SERVER_CONFIG['port']}")
    print("⚡ Ultra-fast parallel processing enabled")
    print(f"🔧 Batch Size: {PERFORMANCE_CONFIG['batch_size']}")
    print(f"⚙️  Max Workers: {PERFORMANCE_CONFIG['max_workers']}")
    print("\n🔑 API Configuration:")
    print(f"   API Key: {ANGEL_ONE_CONFIG['api_key']}")
    print(f"   Client ID: {ANGEL_ONE_CONFIG['client_id']}")
    print(f"   TOTP: {'Enabled ✅' if ANGEL_ONE_CONFIG.get('totp_token') else 'Disabled'}")
    
    if ANGEL_ONE_CONFIG['password'] == 'YOUR_PASSWORD_HERE':
        print("\n⚠️  WARNING: Please add your Angel One password in config.py!")
    
    print("=" * 60)
    
    # Try to initialize Angel One on startup
    if ANGEL_ONE_CONFIG['password'] != 'YOUR_PASSWORD_HERE':
        print("\n🔌 Attempting to connect to Angel One...")
        initialize_angel_one()
    
    # Run Flask server
    app.run(
        host=SERVER_CONFIG['host'], 
        port=SERVER_CONFIG['port'], 
        debug=SERVER_CONFIG['debug']
    )
