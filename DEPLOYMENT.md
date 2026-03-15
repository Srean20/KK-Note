# 🤖 Telegram Money Bot - Server Deployment Guide

## Prerequisites
- Python 3.8 or higher
- pip (Python package manager)
- A server (VPS, Raspberry Pi, or any always-on device)

---

## Step 1: Upload Files to Server

Upload these files to your server:
- `main.py`
- `database.py`
- `models.py`
- `requirements.txt`
- `.env`

You can use:
```bash
# SCP
scp -r /path/to/local/folder user@your-server:/path/to/destination

# Or use Git
git clone <your-repo> /path/to/destination
```

---

## Step 2: Install Dependencies

```bash
cd /path/to/destination

# Create virtual environment (recommended)
python3 -m venv venv
source venv/bin/activate  # On Linux/Mac

# Install requirements
pip install -r requirements.txt
```

---

## Step 3: Configure Bot Token

Edit the `.env` file with your bot token:
```bash
nano .env
```

Make sure it contains:
```
TELEGRAM_BOT_TOKEN=your_bot_token_here
```

---

## Step 4: Test Run

```bash
python3 main.py
```

You should see:
```
🤖 Bot is running... Press Ctrl+C to stop.
📅 Daily summary scheduled at 11:59 PM
```

---

## Step 5: Run as Background Service (Systemd)

### Create a systemd service file:

```bash
sudo nano /etc/systemd/system/telegram-bot.service
```

Add this content:
```ini
[Unit]
Description=Telegram Money Bot
After=network.target

[Service]
Type=simple
User=your-username
WorkingDirectory=/path/to/destination
Environment="PATH=/path/to/destination/venv/bin"
ExecStart=/path/to/destination/venv/bin/python3 main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

### Enable and start the service:

```bash
# Reload systemd
sudo systemctl daemon-reload

# Enable service (start on boot)
sudo systemctl enable telegram-bot

# Start the service
sudo systemctl start telegram-bot

# Check status
sudo systemctl status telegram-bot
```

### Useful commands:
```bash
# Stop bot
sudo systemctl stop telegram-bot

# Restart bot
sudo systemctl restart telegram-bot

# View logs
sudo journalctl -u telegram-bot -f
```

---

## Step 6: Alternative - Using Screen (Simple)

```bash
# Install screen if not installed
sudo apt install screen  # Debian/Ubuntu
sudo yum install screen  # CentOS/RHEL

# Start a screen session
screen -S telegram-bot

# Run the bot
python3 main.py

# Detach from screen (bot keeps running)
# Press: Ctrl+A, then D

# Reattach to screen
screen -r telegram-bot

# Kill screen session
screen -S telegram-bot -X quit
```

---

## Step 7: Alternative - Using PM2 (Node.js Process Manager)

```bash
# Install PM2
npm install -g pm2

# Start the bot
pm2 start main.py --name telegram-bot --interpreter python3

# Save PM2 configuration (auto-start on reboot)
pm2 save

# Enable PM2 on startup
pm2 startup
```

### PM2 Commands:
```bash
# View status
pm2 status

# View logs
pm2 logs telegram-bot

# Restart
pm2 restart telegram-bot

# Stop
pm2 stop telegram-bot
```

---

## Troubleshooting

### Bot not starting:
```bash
# Check Python version
python3 --version  # Should be 3.8+

# Check if token is correct
cat .env

# Check logs
sudo journalctl -u telegram-bot -f
```

### Permission errors:
```bash
# Give execute permission
chmod +x main.py

# Fix ownership
sudo chown -R your-username:your-username /path/to/destination
```

### Database errors:
```bash
# Delete old database and restart
rm telegram_bot.db
sudo systemctl restart telegram-bot
```

---

## Security Tips

1. **Never commit `.env` to Git** - It's in `.gitignore` for a reason
2. **Use firewall** - Block unnecessary ports
3. **Keep system updated** - `sudo apt update && sudo apt upgrade`
4. **Use non-root user** - Don't run bot as root

---

## Support

For issues, check:
- Bot logs: `sudo journalctl -u telegram-bot -f`
- Python errors in terminal output
- Telegram Bot API status
