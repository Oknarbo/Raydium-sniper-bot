#!/usr/bin/env python3
"""
RAYDIUM SNIPER BOT - SDK VERSION - EDUCATIONAL
Uses Raydium SDK for new pool detection and Jupiter API for swaps

EDUCATIONAL PURPOSE ONLY - NOT FOR REAL TRADING
This code is for learning Solana SDK integration, Raydium program interactions, and automated trading patterns.
"""

import asyncio
import logging
import os
import time
import json
import base64
import subprocess
import aiohttp
import httpx
from datetime import datetime
from typing import Dict, Any, Optional
from dataclasses import dataclass
from dotenv import load_dotenv

# Load .env file
load_dotenv()

# ===== POOL COUNTERS =====
class PoolCounters:
    """Global pool counters for tracking detection statistics"""
    def __init__(self):
        self.total_pools_detected = 0
        self.pools_passed_filters = 0
        self.pools_rejected_filters = 0
        self.pools_per_dex = {"raydium": 0}
        self.last_heartbeat = time.time()
        self.heartbeat_interval = 30  # seconds
        
    def increment_detected(self):
        """Increment detected pools counter"""
        self.total_pools_detected += 1
        self.pools_per_dex["raydium"] += 1
        
    def increment_passed(self):
        """Increment pools that passed filters counter"""
        self.pools_passed_filters += 1
        
    def increment_rejected(self):
        """Increment pools that failed filters counter"""
        self.pools_rejected_filters += 1
        
    def should_heartbeat(self):
        """Check if heartbeat should be sent"""
        current_time = time.time()
        if current_time - self.last_heartbeat >= self.heartbeat_interval:
            self.last_heartbeat = current_time
            return True
        return False
        
    def get_stats(self):
        """Return current statistics"""
        return {
            "total_detected": self.total_pools_detected,
            "passed_filters": self.pools_passed_filters,
            "rejected_filters": self.pools_rejected_filters,
            "per_dex": self.pools_per_dex.copy()
        }

# Global pool counter
pool_counters = PoolCounters()

# ===== CONFIGURATION =====
RPC_ENDPOINT = os.getenv('RPC_ENDPOINT', 'https://api.mainnet-beta.solana.com')
RPC_WEBSOCKET_ENDPOINT = os.getenv('RPC_WEBSOCKET_ENDPOINT', 'wss://api.mainnet-beta.solana.com')
HELIUS_RPC_ENDPOINT = os.getenv('HELIUS_RPC_ENDPOINT', 'YOUR_HELIUS_RPC_ENDPOINT_HERE')

# Raydium specific settings
RAYDIUM_MIN_SOL_LIQUIDITY = float(os.getenv('RAYDIUM_MIN_SOL_LIQUIDITY', '0.5'))
RAYDIUM_MAX_SOL_LIQUIDITY = float(os.getenv('RAYDIUM_MAX_SOL_LIQUIDITY', '100.0'))
RAYDIUM_QUOTE_AMOUNT = float(os.getenv('RAYDIUM_QUOTE_AMOUNT', '0.05'))
RAYDIUM_SLIPPAGE_BPS = int(os.getenv('RAYDIUM_SLIPPAGE_BPS', '2000'))
RAYDIUM_AUTO_SELL_DELAY = int(os.getenv('RAYDIUM_AUTO_SELL_DELAY', '180'))
RAYDIUM_TAKE_PROFIT_PERCENT = float(os.getenv('RAYDIUM_TAKE_PROFIT_PERCENT', '300'))
RAYDIUM_STOP_LOSS_PERCENT = float(os.getenv('RAYDIUM_STOP_LOSS_PERCENT', '10'))

# Trailing Stop settings
RAYDIUM_TRAILING_STOP_ENABLED = os.getenv('RAYDIUM_TRAILING_STOP_ENABLED', 'true').lower() == 'true'
RAYDIUM_TRAILING_STOP_PERCENT = float(os.getenv('RAYDIUM_TRAILING_STOP_PERCENT', '5.0'))
RAYDIUM_TRAILING_STOP_ACTIVATION_PERCENT = float(os.getenv('RAYDIUM_TRAILING_STOP_ACTIVATION_PERCENT', '25.0'))
RAYDIUM_IMMEDIATE_STOP_LOSS_PERCENT = float(os.getenv('RAYDIUM_IMMEDIATE_STOP_LOSS_PERCENT', '15.0'))
RAYDIUM_IMMEDIATE_STOP_LOSS_ENABLED = os.getenv('RAYDIUM_IMMEDIATE_STOP_LOSS_ENABLED', 'true').lower() == 'true'
RAYDIUM_PRICE_CHECK_INTERVAL_MS = int(os.getenv('RAYDIUM_PRICE_CHECK_INTERVAL_MS', '1000'))
RAYDIUM_PRICE_CHECK_ENABLED = os.getenv('RAYDIUM_PRICE_CHECK_ENABLED', 'true').lower() == 'true'

# Security filters
RAYDIUM_CHECK_FREEZE = os.getenv('RAYDIUM_CHECK_FREEZE', 'true').lower() == 'true'
RAYDIUM_CHECK_HONEYPOT = os.getenv('RAYDIUM_CHECK_HONEYPOT', 'true').lower() == 'true'
RAYDIUM_CHECK_BURNED = os.getenv('RAYDIUM_CHECK_BURNED', 'true').lower() == 'true'
RAYDIUM_CHECK_MUTABLE = os.getenv('RAYDIUM_CHECK_MUTABLE', 'true').lower() == 'true'
RAYDIUM_CHECK_RENOUNCED = os.getenv('RAYDIUM_CHECK_RENOUNCED', 'true').lower() == 'true'
RAYDIUM_MIN_TOKEN_AGE = int(os.getenv('RAYDIUM_MIN_TOKEN_AGE', '60'))
RAYDIUM_MAX_HOLDERS = int(os.getenv('RAYDIUM_MAX_HOLDERS', '1000'))
RAYDIUM_MIN_HOLDERS = int(os.getenv('RAYDIUM_MIN_HOLDERS', '10'))

# Jupiter API
JUPITER_QUOTE_API = os.getenv('JUPITER_QUOTE_API', 'https://quote-api.jup.ag/v6/quote')
JUPITER_SWAP_API = os.getenv('JUPITER_SWAP_API', 'https://quote-api.jup.ag/v6/swap')

# Logging
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
LOG_FILE = os.getenv('LOG_FILE', 'raydium_sniper.log')
MAX_LOG_SIZE = int(os.getenv('MAX_LOG_SIZE', '10485760'))  # 10MB
BACKUP_COUNT = int(os.getenv('BACKUP_COUNT', '5'))

# ===== RAYDIUM PROGRAM IDS =====
RAYDIUM_LIQUIDITY_PROGRAM_ID_V4 = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"
WSOL_MINT = "So11111111111111111111111111111111111111112"

# ===== LOGGING SETUP =====
def setup_logging():
    """Setup logging with file rotation"""
    logger = logging.getLogger('raydium_sniper')
    logger.setLevel(getattr(logging, LOG_LEVEL.upper()))
    
    # File handler with rotation
    from logging.handlers import RotatingFileHandler
    file_handler = RotatingFileHandler(
        LOG_FILE, 
        maxBytes=MAX_LOG_SIZE, 
        backupCount=BACKUP_COUNT
    )
    
    # Console handler
    console_handler = logging.StreamHandler()
    
    # Format
    formatter = logging.Formatter(
        '[%(levelname)s] [%(asctime)s] %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)
    
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    
    return logger

logger = setup_logging()

# ===== LOGGING FUNCTIONS =====
def log_info(msg):
    """Log info message"""
    logger.info(msg)

def log_warning(msg):
    """Log warning message"""
    logger.warning(msg)

def log_error(msg):
    """Log error message"""
    logger.error(msg)

def log_debug(msg):
    """Log debug message"""
    logger.debug(msg)

# ===== DEBUG LOGGING FUNCTIONS =====
def log_pool_detected(pool_address: str, dex_name: str = "raydium"):
    """Log new pool detection"""
    pool_counters.increment_detected()
    log_debug(f"Pool detected: {pool_address} on {dex_name}")
    
    # Heartbeat if time
    if pool_counters.should_heartbeat():
        log_heartbeat()

def log_filter_result(pool_address: str, filter_name: str, result: bool, reason: str = ""):
    """Log filter check result"""
    if result:
        log_debug(f"Filter PASSED: {filter_name} for {pool_address} - {reason}")
    else:
        log_debug(f"Filter REJECTED: {filter_name} for {pool_address} - {reason}")

def log_pool_filtered(pool_address: str, passed: bool, reason: str = ""):
    """Log final filter result"""
    if passed:
        pool_counters.increment_passed()
        log_info(f"Pool PASSED filters: {pool_address} - {reason}")
    else:
        pool_counters.increment_rejected()
        log_debug(f"Pool REJECTED filters: {pool_address} - {reason}")

def log_heartbeat():
    """Log heartbeat with statistics"""
    stats = pool_counters.get_stats()
    log_info(f"HEARTBEAT: {stats['total_detected']} pools detected, {stats['passed_filters']} passed, {stats['rejected_filters']} rejected")
    log_info(f"Per DEX: {stats['per_dex']}")

# ===== WALLET SETUP =====
def setup_wallet():
    """Setup wallet from .env file"""
    try:
        from solders.keypair import Keypair
        from base58 import b58decode
        
        private_key = os.getenv('PRIVATE_KEY')
        if not private_key:
            raise ValueError("PRIVATE_KEY not set in .env file")
        
        # Decode base58 private key
        secret_key = b58decode(private_key)
        wallet = Keypair.from_bytes(secret_key)
        
        log_info(f"Wallet setup: {wallet.pubkey()}")
        return wallet
        
    except Exception as e:
        log_error(f"Error setting up wallet: {e}")
        raise

# ===== JUPITER API FUNCTIONS =====
async def get_jupiter_quote(input_mint: str, output_mint: str, amount: float, slippage_bps: int = 2000):
    """Get Jupiter quote for swap"""
    try:
        async with httpx.AsyncClient() as client:
            params = {
                'inputMint': input_mint,
                'outputMint': output_mint,
                'amount': str(int(amount * 10**9)),  # Convert to lamports
                'slippageBps': str(slippage_bps),
                'onlyDirectRoutes': 'false'
            }
            
            response = await client.get(JUPITER_QUOTE_API, params=params)
            response.raise_for_status()
            
            quote_data = response.json()
            log_info(f"Jupiter quote received: {quote_data.get('outAmount', 'N/A')} output")
            
            return quote_data
            
    except Exception as e:
        log_error(f"Error getting Jupiter quote: {e}")
        return None

async def get_jupiter_swap_transaction(quote_response: Dict[str, Any]):
    """Get Jupiter swap transaction"""
    try:
        async with httpx.AsyncClient() as client:
            swap_request = {
                'quoteResponse': quote_response,
                'userPublicKey': quote_response.get('userPublicKey'),
                'wrapUnwrapSOL': True
            }
            
            response = await client.post(JUPITER_SWAP_API, json=swap_request)
            response.raise_for_status()
            
            swap_data = response.json()
            log_info("Jupiter swap transaction received")
            
            return swap_data
            
    except Exception as e:
        log_error(f"Error getting Jupiter swap transaction: {e}")
        return None

async def execute_jupiter_swap(swap_data: Dict[str, Any], wallet):
    """Execute Jupiter swap transaction"""
    try:
        from solana.rpc.async_api import AsyncClient
        from solders.transaction import Transaction
        from solders.commitment_config import CommitmentConfig
        
        # Get base64 transaction
        transaction_data = swap_data.get('swapTransaction')
        if not transaction_data:
            raise ValueError("No swap transaction in response")
        
        # Decode base64 transaction
        transaction_bytes = base64.b64decode(transaction_data)
        
        # Deserialize transaction
        transaction = Transaction.from_bytes(transaction_bytes)
        
        # Sign transaction
        transaction.sign([wallet])
        
        # Send transaction
        client = AsyncClient(RPC_ENDPOINT, commitment=CommitmentConfig("confirmed"))
        
        # Convert to base64 for sending
        signed_transaction = base64.b64encode(transaction.serialize()).decode('utf-8')
        
        result = await client.send_raw_transaction(
            signed_transaction,
            opts={"skip_preflight": True, "max_retries": 3}
        )
        
        await client.close()
        
        if result.value:
            tx_hash = result.value
            log_info(f"Swap transaction sent successfully! TX: {tx_hash}")
            return tx_hash
        else:
            raise ValueError("Transaction not sent")
            
    except Exception as e:
        log_error(f"Error executing Jupiter swap: {e}")
        return None

# ===== HOT RELOAD FUNCTION =====
async def reload_env_settings():
    """Reload settings from .env file"""
    try:
        # Reload .env
        load_dotenv(override=True)
        
        # Refresh global variables
        global RAYDIUM_TRAILING_STOP_ENABLED, RAYDIUM_TRAILING_STOP_PERCENT
        global RAYDIUM_TRAILING_STOP_ACTIVATION_PERCENT, RAYDIUM_IMMEDIATE_STOP_LOSS_PERCENT
        global RAYDIUM_IMMEDIATE_STOP_LOSS_ENABLED, RAYDIUM_PRICE_CHECK_INTERVAL_MS
        
        RAYDIUM_TRAILING_STOP_ENABLED = os.getenv('RAYDIUM_TRAILING_STOP_ENABLED', 'true').lower() == 'true'
        RAYDIUM_TRAILING_STOP_PERCENT = float(os.getenv('RAYDIUM_TRAILING_STOP_PERCENT', '5.0'))
        RAYDIUM_TRAILING_STOP_ACTIVATION_PERCENT = float(os.getenv('RAYDIUM_TRAILING_STOP_ACTIVATION_PERCENT', '25.0'))
        RAYDIUM_IMMEDIATE_STOP_LOSS_PERCENT = float(os.getenv('RAYDIUM_IMMEDIATE_STOP_LOSS_PERCENT', '15.0'))
        RAYDIUM_IMMEDIATE_STOP_LOSS_ENABLED = os.getenv('RAYDIUM_IMMEDIATE_STOP_LOSS_ENABLED', 'true').lower() == 'true'
        RAYDIUM_PRICE_CHECK_INTERVAL_MS = int(os.getenv('RAYDIUM_PRICE_CHECK_INTERVAL_MS', '1000'))
        
        log_info("Settings from .env file refreshed")
        
    except Exception as e:
        log_error(f"Error refreshing settings: {e}")

# ===== POSITION TRACKER =====
class PositionTracker:
    """Track positions and apply trailing stop logic"""
    
    def __init__(self):
        self.positions = {}
        self.price_check_interval = RAYDIUM_PRICE_CHECK_INTERVAL_MS / 1000.0
        
    async def add_position(self, token_mint, buy_price, amount, wallet):
        """Add new position"""
        self.positions[token_mint] = {
            'buy_price': buy_price,
            'amount': amount,
            'wallet': wallet,
            'buy_time': time.time(),
            'highest_price': buy_price,
            'trailing_stop_activated': False,
            'immediate_stop_loss_price': buy_price * (1 - RAYDIUM_IMMEDIATE_STOP_LOSS_PERCENT / 100)
        }
        log_info(f"New position added: {token_mint} at price {buy_price} SOL")
        
    async def check_and_update_positions(self):
        """Check all positions and apply trailing stop"""
        for token_mint, position in list(self.positions.items()):
            try:
                current_price = await self.get_token_price(token_mint)
                if current_price:
                    await self.apply_trailing_stop(token_mint, current_price)
            except Exception as e:
                log_error(f"Error checking position {token_mint}: {e}")
                
    async def get_token_price(self, token_mint):
        """Get current token price via Jupiter API"""
        try:
            # Get quote for 1 token (WSOL -> token)
            quote = await get_jupiter_quote(
                input_mint=WSOL_MINT,
                output_mint=token_mint,
                amount=0.000000001,  # Minimal amount for price
                slippage_bps=1000
            )
            if quote:
                # Calculate price in SOL
                input_amount = float(quote.get('inAmount', 0)) / 10**9
                output_amount = float(quote.get('outAmount', 0)) / 10**9
                if output_amount > 0:
                    return input_amount / output_amount
            return None
        except Exception as e:
            log_error(f"Error getting price {token_mint}: {e}")
            return None
            
    async def apply_trailing_stop(self, token_mint, current_price):
        """Apply trailing stop logic"""
        position = self.positions[token_mint]
        buy_price = position['buy_price']
        
        # Check immediate stop-loss
        if current_price <= position['immediate_stop_loss_price']:
            log_info(f"Immediate stop-loss triggered for {token_mint}: {current_price} <= {position['immediate_stop_loss_price']}")
            await self.sell_token(token_mint, "Immediate stop-loss")
            return
            
        # Check trailing stop activation
        if not position['trailing_stop_activated'] and current_price >= buy_price * (1 + RAYDIUM_TRAILING_STOP_ACTIVATION_PERCENT / 100):
            position['trailing_stop_activated'] = True
            log_info(f"Trailing stop activated for {token_mint} at price {current_price}")
            
        # Apply trailing stop
        if position['trailing_stop_activated']:
            if current_price > position['highest_price']:
                position['highest_price'] = current_price
                log_info(f"New highest level for {token_mint}: {current_price}")
                
            trailing_stop_price = position['highest_price'] * (1 - RAYDIUM_TRAILING_STOP_PERCENT / 100)
            if current_price <= trailing_stop_price:
                log_info(f"Trailing stop triggered for {token_mint}: {current_price} <= {trailing_stop_price}")
                await self.sell_token(token_mint, "Trailing stop")
                
    async def sell_token(self, token_mint, reason):
        """Sell token via Jupiter API"""
        try:
            position = self.positions[token_mint]
            wallet = position['wallet']
            amount = position['amount']
            
            log_info(f"Selling token {token_mint}: {reason}")
            
            # Get Jupiter quote (token -> WSOL)
            quote = await get_jupiter_quote(
                input_mint=token_mint,
                output_mint=WSOL_MINT,
                amount=amount,
                slippage_bps=RAYDIUM_SLIPPAGE_BPS
            )
            
            if not quote:
                log_error(f"Unable to get Jupiter quote for selling {token_mint}")
                return
                
            # Get swap transaction
            swap_data = await get_jupiter_swap_transaction(quote)
            
            if not swap_data:
                log_error(f"Unable to get swap transaction for selling {token_mint}")
                return
                
            # Execute swap
            tx_hash = await execute_jupiter_swap(swap_data, wallet)
            
            if tx_hash:
                log_info(f"Sell successful! {token_mint} -> WSOL, TX: {tx_hash}")
                # Remove position
                del self.positions[token_mint]
            else:
                log_error(f"Sell failed for {token_mint}")
                
        except Exception as e:
            log_error(f"Error selling {token_mint}: {e}")

# ===== RAYDIUM SDK WRAPPER =====
class RaydiumSDKWrapper:
    """Wrapper for Raydium SDK via Node.js subprocess"""
    
    def __init__(self):
        self.node_process = None
        self.is_running = False
        self.position_tracker = PositionTracker()
        
    async def start_pool_detection(self, wallet):
        """Start Node.js process for Raydium pool detection"""
        try:
            log_debug("=== RAYDIUM POOL DETECTION START ===")
            log_debug(f"RPC Endpoint: {RPC_ENDPOINT}")
            log_debug(f"WebSocket Endpoint: {RPC_WEBSOCKET_ENDPOINT}")
            log_debug(f"Program ID: {RAYDIUM_LIQUIDITY_PROGRAM_ID_V4}")
            log_debug(f"WSOL Mint: {WSOL_MINT}")
            log_debug(f"Min Liquidity: {RAYDIUM_MIN_SOL_LIQUIDITY}")
            log_debug(f"Max Liquidity: {RAYDIUM_MAX_SOL_LIQUIDITY}")
            
            # Node.js script for Raydium pool detection
            node_script = f'''
const {{ Connection, PublicKey, Keypair }} = require('@solana/web3.js');
const {{ LIQUIDITY_STATE_LAYOUT_V4, MARKET_STATE_LAYOUT_V3 }} = require('@raydium-io/raydium-sdk');
const bs58 = require('bs58');

console.log('=== NODE.JS SCRIPT STARTING ===');
console.log('Checking required modules...');

try {{
    console.log('@solana/web3.js loaded successfully');
    console.log('@raydium-io/raydium-sdk loaded successfully');
    console.log('bs58 loaded successfully');
}} catch (error) {{
    console.error('Module loading error:', error.message);
    process.exit(1);
}}

const RPC_ENDPOINT = process.env.RPC_ENDPOINT || '{RPC_ENDPOINT}';
const RPC_WEBSOCKET_ENDPOINT = process.env.RPC_WEBSOCKET_ENDPOINT || '{RPC_WEBSOCKET_ENDPOINT}';
const QUOTE_MINT = process.env.QUOTE_MINT || 'WSOL';
const MIN_POOL_SIZE = process.env.MIN_POOL_SIZE || '{RAYDIUM_MIN_SOL_LIQUIDITY}';
const MAX_POOL_SIZE = process.env.MAX_POOL_SIZE || '{RAYDIUM_MAX_SOL_LIQUIDITY}';

console.log('Environment variables:');
console.log('RPC_ENDPOINT:', RPC_ENDPOINT);
console.log('RPC_WEBSOCKET_ENDPOINT:', RPC_WEBSOCKET_ENDPOINT);
console.log('MIN_POOL_SIZE:', MIN_POOL_SIZE);
console.log('MAX_POOL_SIZE:', MAX_POOL_SIZE);

const connection = new Connection(RPC_ENDPOINT, {{
    wsEndpoint: RPC_WEBSOCKET_ENDPOINT
}});

console.log('Connection created successfully');

const RAYDIUM_LIQUIDITY_PROGRAM_ID_V4 = new PublicKey('{RAYDIUM_LIQUIDITY_PROGRAM_ID_V4}');
const WSOL_MINT = new PublicKey('{WSOL_MINT}');

console.log('PublicKeys created:');
console.log('RAYDIUM_LIQUIDITY_PROGRAM_ID_V4:', RAYDIUM_LIQUIDITY_PROGRAM_ID_V4.toString());
console.log('WSOL_MINT:', WSOL_MINT.toString());

async function detectNewRaydiumPools() {{
    try {{
        console.log('Setting up onProgramAccountChange...');
        
        const subscriptionId = connection.onProgramAccountChange(
            RAYDIUM_LIQUIDITY_PROGRAM_ID_V4,
            async (updatedAccountInfo) => {{
                try {{
                    console.log('Account change detected!');
                    const poolState = LIQUIDITY_STATE_LAYOUT_V4.decode(updatedAccountInfo.accountInfo.data);
                    const poolOpenTime = parseInt(poolState.poolOpenTime.toString());
                    const currentTime = Math.floor(Date.now() / 1000);

                    if (poolOpenTime > currentTime - 60) {{
                        const poolData = {{
                            poolId: updatedAccountInfo.accountId.toString(),
                            baseMint: poolState.baseMint.toString(),
                            quoteMint: poolState.quoteMint.toString(),
                            poolOpenTime: poolOpenTime,
                            status: poolState.status.toString(),
                            swapQuoteInAmount: poolState.swapQuoteInAmount.toString()
                        }};
                        console.log(JSON.stringify({{ type: 'NEW_RAYDIUM_POOL', data: poolData }}));
                    }}
                }} catch (error) {{
                    console.error('Error processing pool:', error.message);
                }}
            }},
            'confirmed',
            [
                {{ dataSize: LIQUIDITY_STATE_LAYOUT_V4.span }},
                {{
                    memcmp: {{
                        offset: LIQUIDITY_STATE_LAYOUT_V4.offsetOf('quoteMint'),
                        bytes: '{WSOL_MINT}',
                    }},
                }},
                {{
                    memcmp: {{
                        offset: LIQUIDITY_STATE_LAYOUT_V4.offsetOf('status'),
                        bytes: Buffer.from([6, 0, 0, 0, 0, 0, 0, 0]).toString('base64'),
                    }},
                }},
            ]
        );
        
        console.log('Listening for new Raydium pools...');
        console.log('Subscription ID:', subscriptionId);
        
        // Keep process alive
        process.stdin.resume();
        
        // Send heartbeat every 10 seconds
        setInterval(() => {{
            console.log('Node.js heartbeat - still listening...');
        }}, 10000);
        
    }} catch (error) {{
        console.error('Error setting up pool detection:', error.message);
        console.error('Stack trace:', error.stack);
        process.exit(1);
    }}
}}

console.log('Starting pool detection...');
detectNewRaydiumPools().catch(error => {{
    console.error('Fatal error in detectNewRaydiumPools:', error.message);
    console.error('Stack trace:', error.stack);
    process.exit(1);
}});

console.log('=== NODE.JS SCRIPT LOADED ===');
'''
            
            # Start Node.js process
            env = os.environ.copy()
            env['RPC_ENDPOINT'] = RPC_ENDPOINT
            env['RPC_WEBSOCKET_ENDPOINT'] = RPC_WEBSOCKET_ENDPOINT
            
            log_debug("Starting Node.js process...")
            log_debug(f"Environment: RPC={env['RPC_ENDPOINT']}")
            
            self.node_process = subprocess.Popen(
                ['node', '-e', node_script],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                text=True,
                bufsize=1,
                universal_newlines=True
            )
            
            log_debug(f"Node.js process started: PID={self.node_process.pid}")
            
            # Check if process is still active
            if self.node_process.poll() is not None:
                log_error(f"Node.js process closed immediately! Exit code: {self.node_process.poll()}")
                # Read stderr to see error
                stderr_output = self.node_process.stderr.read()
                if stderr_output:
                    log_error(f"Node.js stderr: {stderr_output}")
                raise RuntimeError("Node.js process closed immediately")
            
            self.is_running = True
            log_info("Node.js Raydium SDK process started")
            
            # Start async task for reading output
            log_debug("Starting output reader task...")
            asyncio.create_task(self._read_node_output(wallet))
            
        except Exception as e:
            log_error(f"Error starting Raydium SDK: {e}")
            raise
    
    async def _read_node_output(self, wallet):
        """Read output from Node.js process"""
        try:
            log_debug("=== RAYDIUM OUTPUT READER START ===")
            log_debug("Waiting for Node.js output...")
            
            # Start stderr reader task
            asyncio.create_task(self._read_stderr())
            
            while self.is_running and self.node_process:
                line = self.node_process.stdout.readline()
                if not line:
                    log_debug("No more output from Node.js")
                    break
                
                line = line.strip()
                if not line:
                    continue
                
                log_debug(f"Node.js output: {line}")
                
                try:
                    # Try to parse JSON
                    if line.startswith('{'):
                        data = json.loads(line)
                        log_debug(f"JSON parsed: {data}")
                        if data.get('type') == 'NEW_RAYDIUM_POOL':
                            log_debug("NEW POOL DETECTED!")
                            await self.process_detected_pool(data['data'], wallet)
                    else:
                        log_info(f"Node.js: {line}")
                        
                except json.JSONDecodeError:
                    log_debug(f"JSON parse error: {line}")
                    log_info(f"Node.js: {line}")
                    
        except Exception as e:
            log_error(f"Error reading Node.js output: {e}")
            log_debug(f"Exception details: {type(e).__name__}")
    
    async def _read_stderr(self):
        """Read stderr from Node.js process"""
        try:
            log_debug("=== RAYDIUM STDERR READER START ===")
            while self.is_running and self.node_process:
                line = self.node_process.stderr.readline()
                if not line:
                    break
                
                line = line.strip()
                if line:
                    log_error(f"Node.js stderr: {line}")
                    
        except Exception as e:
            log_error(f"Error reading stderr: {e}")
    
    async def process_detected_pool(self, pool_data, wallet):
        """Process detected Raydium pool"""
        try:
            pool_id = pool_data['poolId']
            base_mint = pool_data['baseMint']
            
            # Log pool detection
            log_pool_detected(pool_id, "raydium")
            
            log_info(f"NEW RAYDIUM POOL DETECTED: {pool_id}")
            log_info(f"Base Mint: {base_mint}")
            
            # Validate pool
            if await self.should_buy_token(base_mint):
                log_info(f"Pool passed all filters - attempting purchase")
                await self.buy_token(base_mint, wallet)
            else:
                log_info(f"Pool rejected - did not pass filters")
                
        except Exception as e:
            log_error(f"Error processing pool: {e}")
    
    async def should_buy_token(self, base_mint):
        """Check if token should be bought"""
        try:
            log_debug(f"Checking filters for token: {base_mint}")
            
            # Implement all filters here
            # For now returning True for testing
            
            # Log final result
            result = True
            reason = "All filters passed (testing mode)"
            
            log_pool_filtered(base_mint, result, reason)
            return result
            
        except Exception as e:
            log_error(f"Error checking filters: {e}")
            log_pool_filtered(base_mint, False, f"Error: {e}")
            return False
    
    async def buy_token(self, base_mint, wallet):
        """Buy token via Jupiter API"""
        try:
            log_info(f"PURCHASE ATTEMPT: {base_mint}")
            
            # Get Jupiter quote (WSOL -> token)
            quote = await get_jupiter_quote(
                input_mint=WSOL_MINT,
                output_mint=base_mint,
                amount=RAYDIUM_QUOTE_AMOUNT,
                slippage_bps=RAYDIUM_SLIPPAGE_BPS
            )
            
            if not quote:
                log_error("Unable to get Jupiter quote")
                return
            
            # Get swap transaction
            swap_data = await get_jupiter_swap_transaction(quote)
            
            if not swap_data:
                log_error("Unable to get swap transaction")
                return
            
            # Execute swap
            tx_hash = await execute_jupiter_swap(swap_data, wallet)
            
            if tx_hash:
                log_info(f"Purchase successful! Token: {base_mint}, TX: {tx_hash}")
                
                # Add position to tracker
                await self.position_tracker.add_position(
                    token_mint=base_mint,
                    buy_price=RAYDIUM_QUOTE_AMOUNT,  # Price in SOL
                    amount=1.0,  # Token amount
                    wallet=wallet
                )
                
                # Start price checking task
                asyncio.create_task(self.price_checking_loop())
                
                # You can add position tracking here
            else:
                log_error("Purchase failed")
            
        except Exception as e:
            log_error(f"Error during purchase: {e}")
    
    async def price_checking_loop(self):
        """Loop for checking position prices"""
        while self.is_running and self.position_tracker.positions:
            try:
                await self.position_tracker.check_and_update_positions()
                await asyncio.sleep(self.position_tracker.price_check_interval)
            except Exception as e:
                log_error(f"Error in price checking loop: {e}")
                await asyncio.sleep(1)
    
    def stop(self):
        """Stop Node.js process"""
        if self.node_process:
            self.node_process.terminate()
            self.node_process = None
        self.is_running = False
        log_info("Node.js Raydium SDK process stopped")

# ===== RAYDIUM SNIPER BOT =====
class RaydiumSniperBot:
    """Main Raydium sniper bot"""
    
    def __init__(self):
        self.raydium_sdk = RaydiumSDKWrapper()
        self.is_running = False
        
    async def start(self):
        """Start Raydium sniper bot"""
        try:
            log_info("RAYDIUM SNIPER BOT STARTING...")
            
            # Setup wallet
            wallet = setup_wallet()
            
            # Setup RPC endpoint
            log_info(f"RPC Endpoint: {RPC_ENDPOINT}")
            log_info(f"Quote Amount: {RAYDIUM_QUOTE_AMOUNT} SOL")
            log_info(f"Min Liquidity: {RAYDIUM_MIN_SOL_LIQUIDITY} SOL")
            log_info(f"Max Liquidity: {RAYDIUM_MAX_SOL_LIQUIDITY} SOL")
            
            # Log initial settings
            log_debug(f"Debug logging enabled: {LOG_LEVEL}")
            log_debug(f"Pool counters initialized: {pool_counters.get_stats()}")
            
            # Start Raydium SDK
            await self.raydium_sdk.start_pool_detection(wallet)
            
            self.is_running = True
            log_info("Raydium Sniper Bot is active and listening for new pools!")
            
            # Start hot reload task
            asyncio.create_task(self.hot_reload_loop())
            
            # Start heartbeat task
            asyncio.create_task(self.heartbeat_loop())
            
            # Wait until bot stops
            while self.is_running:
                await asyncio.sleep(1)
                
        except KeyboardInterrupt:
            log_info("Stopping bot...")
        except Exception as e:
            log_error(f"Error in main loop: {e}")
        finally:
            await self.stop()
    
    async def hot_reload_loop(self):
        """Loop for refreshing settings from .env file"""
        while self.is_running:
            try:
                await asyncio.sleep(30)  # Refresh every 30 seconds
                await reload_env_settings()
            except Exception as e:
                log_error(f"Error in hot reload loop: {e}")
                await asyncio.sleep(5)
    
    async def heartbeat_loop(self):
        """Loop for heartbeat messages with statistics"""
        while self.is_running:
            try:
                await asyncio.sleep(30)  # Heartbeat every 30 seconds
                if pool_counters.should_heartbeat():
                    log_heartbeat()
            except Exception as e:
                log_error(f"Error in heartbeat loop: {e}")
                await asyncio.sleep(5)
    
    async def stop(self):
        """Stop bot"""
        self.is_running = False
        self.raydium_sdk.stop()
        log_info("Raydium Sniper Bot stopped")

# ===== MAIN FUNCTION =====
async def main():
    """Main function"""
    bot = RaydiumSniperBot()
    await bot.start()

if __name__ == "__main__":
    asyncio.run(main())
