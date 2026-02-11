#!/bin/bash

# 🚀 Quick Deployment Setup Script
# This script prepares your project for deployment

set -e

echo "🚀 Property Voice Agent - Deployment Setup"
echo "=========================================="
echo ""

# Check if requirements.txt exists
if [ ! -f "requirements.txt" ]; then
    echo "📦 Generating requirements.txt..."
    uv pip compile pyproject.toml -o requirements.txt
    echo "✅ requirements.txt created"
else
    echo "✅ requirements.txt already exists"
fi

# Check if .gitignore exists
if [ ! -f ".gitignore" ]; then
    echo "⚠️  .gitignore not found - creating one..."
    cat > .gitignore << 'EOF'
# Environment variables
.env
.env.local
.env.*.local

# Python
__pycache__/
*.py[cod]
*$py.class
.venv/
venv/

# IDE
.vscode/
.idea/

# OS
.DS_Store

# Logs
*.log
EOF
    echo "✅ .gitignore created"
else
    echo "✅ .gitignore already exists"
fi

# Check if .env.local is in .gitignore
if ! grep -q ".env.local" .gitignore 2>/dev/null; then
    echo "⚠️  Adding .env.local to .gitignore..."
    echo ".env.local" >> .gitignore
    echo "✅ .env.local added to .gitignore"
fi

echo ""
echo "📋 Deployment Checklist:"
echo "========================"
echo ""
echo "✅ requirements.txt generated"
echo "✅ .gitignore configured"
echo "✅ vercel.json created (for Vercel deployment)"
echo "✅ render.yaml created (for Render deployment)"
echo ""
echo "🎯 Next Steps:"
echo "=============="
echo ""
echo "1. Initialize Git (if not already):"
echo "   git init"
echo "   git add ."
echo "   git commit -m 'Initial commit'"
echo ""
echo "2. Push to GitHub:"
echo "   gh repo create property-voice-agent --private --source=. --remote=origin --push"
echo "   # OR manually create repo on GitHub and push"
echo ""
echo "3. Deploy Frontend + API:"
echo "   Option A - Vercel:"
echo "     - Install: npm install -g vercel"
echo "     - Deploy: vercel"
echo "     - Add environment variables in Vercel dashboard"
echo ""
echo "   Option B - Render:"
echo "     - Go to render.com"
echo "     - Create Web Service from your GitHub repo"
echo "     - Use: uvicorn server:app --host 0.0.0.0 --port \$PORT"
echo ""
echo "4. Deploy Agent Server:"
echo "   - Go to render.com"
echo "   - Create Background Worker from your GitHub repo"
echo "   - Use: python finalAgent.py start"
echo "   - Add ALL environment variables from .env.local"
echo ""
echo "📖 For detailed instructions, see: deployment_guide.md"
echo ""
echo "⚠️  IMPORTANT: Never commit .env.local to Git!"
echo "   Your API keys are sensitive and should only be set as environment variables"
echo "   in your deployment platform."
echo ""
