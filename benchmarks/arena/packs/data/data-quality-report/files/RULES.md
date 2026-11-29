# Customer data quality rules

Inputs: `data/customers.csv` (header `customer_id,email,phone,country,postal_code,birth_date,iban,account_id,signup_date,referrer_id`,
UTF-8, standard CSV) and `data/accounts.csv` (`account_id,status`). Values are used EXACTLY as
they appear in the file (no trimming, no case folding) unless a rule says otherwise. "Digit"
always means an ASCII digit 0-9 and "letter" an ASCII letter (so Arabic-Indic digits, accented
letters and the like never match). Rows are numbered 1, 2, 3, ... in file order (header excluded).
The reference date for every age and "not in the future" rule is **2024-06-30**.

A row can violate several rules; report each violated rule. Rules:

- **R01 email format**: the whole value matches `[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}`
  (so surrounding whitespace, a missing `@`, or a missing dot after the `@` violate it; an empty value violates it).
- **R02 email unique**: compare emails lower-cased (Python `str.lower`); every row whose lower-cased,
  non-empty email appears in two or more rows violates (ALL the rows of the group, not only the later ones).
- **R03 phone**: remove every space, hyphen, dot and parenthesis; the rest must be `+`, then a non-zero digit, then 7 to 14 more
  digits (8 to 15 digits in total). Additionally, when the row's country is one of the six in R04, the cleaned number must
  start with that country's calling code: DE +49, FR +33, US +1, GB +44, NL +31, ES +34.
- **R04 country**: exactly one of DE, FR, US, GB, NL, ES (upper case, nothing else).
- **R05 postal code**, evaluated only when the country satisfies R04 (otherwise R05 is not reported for the row).
  DE and FR: five digits. US: five digits, optionally `-` and four digits. GB: one or two letters, a digit, an
  optional letter or digit, one space, a digit, two letters (upper-case letters only). NL: four digits, an optional
  single space, two upper-case letters. ES: five digits whose first two digits form a number from 01 to 52.
- **R06 birth date**: a real calendar date written `YYYY-MM-DD`, and the person's age in whole years on the reference date is
  between 18 and 110 inclusive (someone whose 18th birthday is exactly 2024-06-30 is 18; born 2006-07-01 is 17).
- **R07 IBAN**, evaluated only when the value is non-empty after removing ASCII spaces (an empty IBAN is allowed):
  after removing spaces it must match `[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}` (upper case only), its first two letters must equal the
  row's country value, and it must pass the ISO 7064 mod-97 check (move the first four characters to the end, replace each
  letter by two digits A=10 ... Z=35, the resulting integer mod 97 equals 1).
- **R08 account exists**: account_id is exactly equal to some account_id in `accounts.csv`.
- **R09 account active**: evaluated only when R08 holds: the account's status is exactly `active`.
- **R10 signup date**: a real calendar date `YYYY-MM-DD` between 2015-01-01 and 2024-06-30 inclusive; and, when the row's
  birth_date is a real calendar date (whatever its age), signup_date is not earlier than the person's 16th birthday, compared
  as (year, month, day) tuples against (birth year + 16, birth month, birth day).
- **R11 referrer**: an empty referrer_id is fine; otherwise it must be exactly equal to the customer_id of some row of the
  file and must not be the row's own customer_id.
- **R12 customer id unique**: every row whose customer_id appears in two or more rows violates.
