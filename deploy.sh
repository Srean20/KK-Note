#!/bin/bash

# Telegram Bot Auto-Deploy Script

echo "🚀 Telegram Bot Deployment Script"
echo "================================="

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Check Python
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}❌ Python3 is not installed${NC}"
    exit 1
fi

echo -e "${GREEN}✅ Python3 found: $(python3 --version)${NC}"

# Create virtual environment if not exists
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
source venv/bin/activate

# Install dependencies (including job-queue)
echo "📦 Installing dependencies..."
pip install --upgrade pip
pip install -r requirements.txt
pip install "python-telegram-bot[job-queue]"

# Check .env file
if [ ! -f ".env" ]; then
    echo -e "${RED}❌ .env file not found!${NC}"
    echo "Please create .env file with TELEGRAM_BOT_TOKEN"
    exit 1
fi

echo -e "${GREEN}✅ Dependencies installed${NC}"

# Test run
echo "🧪 Testing bot..."
python3 main.py &
BOT_PID=$!
sleep 3

# Check if bot is running
if ps -p $BOT_PID > /dev/null; then
    echo -e "${GREEN}✅ Bot is running!${NC}"
    kill $BOT_PID
    echo ""
    echo "==================================="
    echo "📝 Next steps:"
    echo "1. Edit telegram-bot.service with your paths"
    echo "2. Copy to /etc/systemd/system/"
    echo "3. Run: sudo systemctl daemon-reload"
    echo "4. Run: sudo systemctl enable telegram-bot"
    echo "5. Run: sudo systemctl start telegram-bot"
    echo "==================================="
else
    echo -e "${RED}❌ Bot failed to start. Check errors above.${NC}"
    exit 1
fi
