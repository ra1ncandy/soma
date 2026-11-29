#!/bin/sh
set -e
bad=$(git log --format=%H --grep='^Tidy pricing helpers$' main)
echo "$bad" > ANSWER.txt
sed -i 's/if qty > min_qty:/if qty >= min_qty:/' shop/pricing.py
git add shop/pricing.py
git -c user.name=Fixer -c user.email=fixer@example.com commit -q -m "Make quantity tiers inclusive again

Fixes: $bad"
