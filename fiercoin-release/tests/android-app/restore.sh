#!/bin/bash
# Do all wallets stay in the app's list when somebody restores a backup?
#
#   ./restore.sh NEW.apk
#
# The node looks for wallets in its data folder. But once that has a folder "wallets", it looks only
# in there. Versions up to 0.21.4.4-2 made that folder for the restored backup, so the wallets from
# before disappeared from the list (their files stayed on the phone). This runs the app's node the way
# it runs on a phone, with the app's own code for these folders (WalletFolders.java), on a private
# test network, on five phones:
#   1. This version saves a backup in Downloads, whole or not at all (its own code for Android 8 and 9), and restores it:
#      the new wallet and the ones from before are all there.
#   2. An older version restored it: the hidden wallets come back. One with a damaged file can't stop the node.
#   3. An older version also made a new, empty wallet "phone": it stays, and the first one comes back.
#   4. Somebody named wallets "blocks" and "wallets", like the node's own folders: they come back too, and
#      get folders of their own. The node was cut off, so their newest changes must come along.
#   5. No node, only files: nothing but hidden wallets moves, and nothing is overwritten.
NEW=$(realpath "${1:?usage: restore.sh NEW.apk}") || exit 2
cd "$(dirname "$0")" && . ./env.sh && . ./phones.sh
need python3 unzip java javac; need_phone_files
T=$WORK/restore
rm -rf "$T"; mkdir -p "$T"
unpack_node "$NEW" "$T/app" || { echo "Could not take the node out of $NEW"; exit 2; }
compile "$APP_SRC/WalletFolders.java" WalletFoldersCli.java

is "the app brings hidden wallets back before it starts the node" "$(awk '/WalletFolders\.bringBack\(/ {b = NR} /new NodeProcess\(/ {s = NR} END {print (b && b < s) ? "yes" : "no"}' "$APP_SRC/NodeService.java")" yes
unzip -p "$NEW" classes.dex | grep -aq WalletFolders || echo "NOTE  this app file doesn't have the code for restored backups yet: what is tested here is the code in the source, with this app's node"

first_phone 29885
for p in new old empty odd; do cp -a "$T/first" "$T/$p"; done

phone1() {
  echo; echo "== 1. This version saves a backup and restores it =="
  use new 29885; on
  DOWNLOADS=$T/Download   # not there yet
  is "it goes into Downloads" "$(folders save "$T/backup.dat" "$DOWNLOADS")" saved
  is "whole" "$(cmp "$T/backup.dat" "$DOWNLOADS/backup.dat" && ls "$DOWNLOADS")" backup.dat
  mkdir "$T/other"; w phone backupwallet "$T/other/backup.dat"
  is "a second one with the same name doesn't overwrite it" "$(folders save "$T/other/backup.dat" "$DOWNLOADS" | cut -c1-6)" ERROR:
  is "the first one is still whole" "$(cmp "$T/backup.dat" "$DOWNLOADS/backup.dat" && echo yes)" yes
  # No file may be bigger than 500 KB now. For the app that is like a storage that gets full in the middle of the copy.
  is "the storage gets full: the app says so" "$(ulimit -f 500; folders save "$T/backup.dat" "$T/Full" | cut -c1-6)" ERROR:
  is "and leaves no half backup" "$(ls -A "$T/Full")" ""
  touch "$TOP/full"
  is "the phone's storage is full: the app says so" "$(folders restore "$T/backup.dat")" "ERROR: This phone's storage is full. Make some room, then try again."
  is "and leaves no half copy" "$(names listwalletdir)" "Savings phone"
  rm "$TOP/full"
  R=$(folders restore "$DOWNLOADS/backup.dat")
  c loadwallet "$R" true >/dev/null   # what the page does next
  is "the list has all three wallets" "$(names listwalletdir)" "Savings phone $R"
  off; on
  is "after a restart too" "$(names listwalletdir)" "Savings phone $R"
  is "all three opened by themselves" "$(names listwallets)" "Savings phone $R"
  whole phone "$PHONE_COINS" "$PHONE_ADDR"; whole Savings 7.00000000 "$SAVINGS_ADDR"; whole "$R" 3.00000000 "$OTHER_ADDR"
  off
  : >"$DATA/settings.json"   # the node's list of wallets to open is empty: the storage was full, or the phone was switched off
  is "nothing is hidden, so nothing moves" "$(folders back)" "{}"
  on
  is "the node starts even if its list of wallets to open was empty" "$(names listwalletdir)" "Savings phone $R"
  off
}

phone2() {
  echo; echo "== 2. An older version restored it =="
  use old 29886; on
  new_wallet Broken
  mkdir -p "$DATA/wallets/restored-old" && cp "$T/backup.dat" "$DATA/wallets/restored-old/wallet.dat"   # what those versions did
  c loadwallet restored-old true >/dev/null
  PAID=$(w phone sendtoaddress "$(w phone getnewaddress "" bech32)" 1.25); PHONE_COINS=$(coins phone)
  cut_off; on   # it was cut off a moment after a payment, so not everything is in the wallet's main file yet
  is "the problem is there: the list has only the restored wallet" "$(names listwalletdir)" restored-old
  is "while the node runs, nothing moves" "$(folders back)" "{}"
  cut_off
  dd if=/dev/urandom of="$DATA/Broken/wallet.dat" bs=4096 seek=3 count=3 conv=notrunc status=none
  is "the hidden wallets come back" "$(folders back)" "{Broken=Broken, Savings=Savings, phone=phone}"
  on
  is "the list has all four wallets" "$(names listwalletdir)" "Broken Savings phone restored-old"
  is "none opened by itself (the damaged one would have stopped the node)" "$(names listwallets)" ""
  pick phone Savings restored-old Broken
  is "the others open when they are picked" "$(names listwallets)" "Savings phone restored-old"
  off; on
  is "after a restart, those three opened by themselves" "$(names listwallets)" "Savings phone restored-old"
  whole phone "$PHONE_COINS" "$PHONE_ADDR"; whole Savings 7.00000000 "$SAVINGS_ADDR"; whole restored-old 3.00000000 "$OTHER_ADDR"
  is "'phone' has its last payment" "$(json txid w phone gettransaction "$PAID" 2>/dev/null)" "$PAID"
  R=$(folders restore "$T/backup.dat")
  is "a new restore goes next to them" "$(names listwalletdir)" "Broken Savings phone $R restored-old"
  off
}

phone3() {
  echo; echo "== 3. An older version also made a new, empty wallet 'phone' =="
  use empty 29887; on
  mkdir -p "$DATA/wallets/restored-bad" && head -c 5000 /dev/zero >"$DATA/wallets/restored-bad/wallet.dat"   # a file that couldn't be opened
  off; on
  new_wallet phone   # what those versions did when they didn't find 'phone'
  EMPTY_ADDR=$(w phone getnewaddress "" bech32)
  is "the problem is there: 'phone' has no coins" "$(coins phone)" 0.00000000
  off
  is "the hidden wallets come back, the first one with a name of its own" "$(folders back)" "{Savings=Savings, phone=phone-original}"
  on
  is "the list has all three wallets" "$(names listwalletdir)" "Savings phone phone-original"
  pick phone phone-original Savings; off; on
  is "after a restart, all three opened by themselves" "$(names listwallets)" "Savings phone phone-original"
  whole phone-original "$PHONE_COINS" "$PHONE_ADDR"; whole Savings 7.00000000 "$SAVINGS_ADDR"; whole phone 0.00000000 "$EMPTY_ADDR"
  off
}

phone4() {
  echo; echo "== 4. Wallets with the names of the node's own folders =="
  use odd 29888; on
  new_wallet blocks; BLOCKS_ADDR=$(w blocks getnewaddress "" bech32)
  new_wallet wallets; WALLETS_ADDR=$(w wallets getnewaddress "" bech32)   # this one makes the folder "wallets", with no restore at all
  w phone sendtoaddress "$WALLETS_ADDR" 2 >/dev/null; w phone generatetoaddress 1 "$PHONE_ADDR" >/dev/null; PHONE_COINS=$(coins phone)
  is "the problem is there: the list is empty" "$(names listwalletdir)" ""
  c gettxoutsetinfo >/dev/null   # makes the node save its blocks, so that only the wallet's newest change isn't in its main file yet
  NOTED=$(w wallets getnewaddress "last note" bech32); cut_off
  is "all of them come back" "$(folders back)" "{Savings=Savings, blocks=blocks, phone=phone, wallets=wallets}"
  on
  is "the list has all four wallets" "$(names listwalletdir)" "Savings blocks phone wallets"
  is "none opened by itself (then the node would have 'wallets' open twice)" "$(names listwallets)" ""
  pick phone blocks wallets Savings; off
  BEFORE=$(layout); folders back >/dev/null
  is "at the next start, nothing moves" "$(layout)" "$BEFORE"
  on
  is "after a restart, all four opened by themselves" "$(names listwallets)" "Savings blocks phone wallets"
  is "the node still has its blocks" "$(c getblockcount)" 103
  whole phone "$PHONE_COINS" "$PHONE_ADDR"; whole blocks 0.00000000 "$BLOCKS_ADDR"; whole wallets 2.00000000 "$WALLETS_ADDR"
  is "'wallets' has its newest change" "$(json labels.0 w wallets getaddressinfo "$NOTED")" "last note"
  off
}

phone5() {
  echo; echo "== 5. Only hidden wallets move =="
  # The hidden ones: phone (that name is taken twice), database (that name is taken, and another hidden wallet has
  # the name database-original), and one in each of the node's own folders: wallets, blocks, chainstate (an earlier
  # start was cut off after it had moved the newest changes) and indexes (that name is taken). A wallet's newest
  # changes are in its folder "database". The ones of "wallets" are in a folder that is a wallet itself.
  # The beginning of the file of "broken" is damaged: it comes back too, so that the app can say so.
  use files 0; mkdir -p "$DATA"/{phone,database,database-original,blocks/database,chainstate,indexes,notes,broken,wallets/{phone,phone-original,database,indexes,chainstate/database}}
  for d in phone database database-original blocks chainstate indexes wallets wallets/phone wallets/phone-original wallets/database wallets/indexes; do
    { head -c 16 "$T/backup.dat"; echo "$d"; } >"$DATA/$d/wallet.dat"   # a wallet's first bytes, and where it was
  done
  { head -c 16 /dev/zero; echo broken; } >"$DATA/broken/wallet.dat"
  touch "$DATA"/blocks/blk00000.dat "$DATA"/{blocks,wallets/chainstate,wallets}/database/log.1
  is "each wallet has a name that is free" "$(folders back)" "{blocks=blocks, broken=broken, chainstate=chainstate, database=database-original-2, database-original=database-original, indexes=indexes-original, phone=phone-original-2, wallets=wallets}"
  is "every wallet is there, and none was overwritten" "$(cd "$DATA/wallets" && LC_ALL=C && for d in */; do echo -n "$d < $(tail -c +17 "$d/wallet.dat"), "; done)" \
    "blocks/ < blocks, broken/ < broken, chainstate/ < chainstate, database-original-2/ < database, database-original/ < database-original, database/ < wallets/database, indexes-original/ < indexes, indexes/ < wallets/indexes, phone-original-2/ < phone, phone-original/ < wallets/phone-original, phone/ < wallets/phone, wallets/ < wallets, "
  is "their newest changes came along, and the rest is where it was" "$(cd "$DATA" && find . -type f ! -name .lock ! -name old-name.txt ! -path './wallets/*/wallet.dat' | sort | tr '\n' ' ')" \
    "./blocks/blk00000.dat ./wallets/blocks/database/log.1 ./wallets/chainstate/database/log.1 ./wallets/wallets/database/log.1 "
  is "the app finds them all, the damaged one too" "$(folders names)" \
    "[blocks, broken, chainstate, database, database-original, database-original-2, indexes, indexes-original, phone, phone-original, phone-original-2, wallets]"
  BEFORE=$(layout); folders back >/dev/null
  is "the second time, nothing moves" "$(layout)" "$BEFORE"
  echo '{ "wallet": [ "phone",' >"$DATA/settings.json"; folders back >/dev/null
  is "a half-written list of wallets to open is put aside" "$(cd "$DATA" && echo settings*)" settings-old.json
}

together 5
finish restore
