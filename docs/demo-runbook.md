# Hackathon demonstration runbook

Use the production demo account created with `scripts/bootstrap_demo.py`, or register locally and choose **Explore synthetic demo**. The synthetic Annapurna shop contains 64 products, eight categories, eight suppliers, 40 customers, around 20 months of historical sales, supplier quotes, expenses, credit and near-expiry batches. It is labeled synthetic and uses a fixed seed. Keep real merchant shops separate.

For the live transaction scenarios, create a fresh shop called **Demo Transactions**. Add a Rice product (unit `kg`, purchase price ₹45, selling price ₹60) with 20 kg opening stock, and add one customer named **Ramesh**. This keeps the transaction results easy to explain and avoids modifying the historical demo shop.

## 1. Voice-based sale

On the assistant page, focus the message field and dictate with Wispr Flow: “Aaj maine 5 kilo chawal ₹300 mein becha.” Review the inserted text and submit it. Show the proposed sale before selecting **Approve**. The sale records ₹300 and deducts 5 kg from Rice. Open Products and Reports to show the 15 kg balance and updated revenue. Browser speech output can read the assistant's response when enabled. A keyboard entry of the same command is the fallback when Flow is unavailable.

## 2. Customer udhaar

Dictate “Ramesh ne ₹500 ka samaan udhaar liya.” Review and approve the proposed credit charge. Open the customer credit page and show Ramesh's ₹500 outstanding balance. This is a manual ledger charge; it does not deduct inventory. To record item-level stock as well, create a credit sale through the Sales form.

## 3. Most profitable product

Ask “Is mahine meri dukaan ka sabse profitable product kaunsa hai?” The assistant reads the shop's recorded sales and item cost snapshots, then names the top product by gross profit and shows a product card. On the fresh transaction shop, Rice is the only sold product. The Reports page shows the same ranking and date range. This is a deterministic database calculation, not a GPT estimate.

## 4. ₹10,000 purchase plan

Switch to the **synthetic Annapurna demo shop** and ask: “Mere paas ₹10,000 ka budget hai. Agle hafte ke liye kya samaan kharidun jisse maximum munafa ho?” The assistant saves a draft plan. Open **Smart Purchase Planner** to inspect its budget, supplier quantities, forecast assumptions and expected incremental profit. Adjust a quantity if desired and approve the saved recommendation. Approval does not place a supplier order; use the Purchasing page for that separate action.

## 5. Expiry loss prevention

In the synthetic shop, open **Notifications** and choose **Check now**. Open a near-expiry alert. It shows batch quantity, the last 14 days of recorded sales velocity, estimated stock and cost value at risk, and a suggested action. When margin allows, the example promotion price stays at or above that batch's cost. The app does not change prices automatically; the shopkeeper decides whether to promote, return or take another action.

## Verification

`scripts/smoke_phase5.py` covers assistant reads, sale approval, multi-intent execution and rejection. `scripts/smoke_phase8.py` covers a ₹10,000 optimization scenario. `scripts/smoke_phase9.py` checks expiry alerts and real-data summaries. `scripts/smoke_phase10.py` tests concurrent sales and security boundaries. Check the exact voice dictation and browser speech output manually on a device with Wispr Flow and supported voices installed.
