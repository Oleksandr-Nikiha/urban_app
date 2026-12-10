#!/usr/bin/env python3
"""
Скрипт синхронізації та валідації спільного коду (Shared Code) між сайтами:
- web-shop (сайт закладу; бренди в web-shop/brands/<id>)
- web-group (портал мережі)

Тут лише модулі, які використовують обидва сайти. Компоненти кошика, чекауту
та трекінгу живуть тільки в web-shop і беруть дані закладу з brand-конфігу.

Джерелом правди є директорія web-shared/.
Спільні модулі:
- types: catalog.ts, cart.ts, order.ts, user.ts
- utils: phone.ts, bonus.ts, address.ts, productOptions.ts
- hooks: useModalBehavior.ts, useScrollSpy.ts
- api: bonuses.ts
- context: CartContext.tsx (для сайтів із кошиком)
- components/cabinet: TelegramLoginWidget.tsx, OrdersHistoryTab.tsx, LoyaltyBonusTab.tsx
- components/ui: UserAvatar.tsx
"""

import argparse
import filecmp
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHARED_DIR = ROOT / "web-shared"

# Перелік спільних файлів відносно web-shared/ та їх цільове розташування у сайтах
SHARED_MAPPINGS = [
    ("types/catalog.ts", ["web-shop/src/types/catalog.ts", "web-group/src/types/catalog.ts"]),
    ("types/cart.ts", ["web-shop/src/types/cart.ts", "web-group/src/types/cart.ts"]),
    ("types/order.ts", ["web-shop/src/types/order.ts", "web-group/src/types/order.ts"]),
    ("types/user.ts", ["web-shop/src/types/user.ts", "web-group/src/types/user.ts"]),
    ("utils/phone.ts", ["web-shop/src/utils/phone.ts", "web-group/src/utils/phone.ts"]),
    ("utils/bonus.ts", ["web-shop/src/utils/bonus.ts", "web-group/src/utils/bonus.ts"]),
    ("utils/address.ts", ["web-shop/src/utils/address.ts", "web-group/src/utils/address.ts"]),
    ("hooks/useModalBehavior.ts", ["web-shop/src/hooks/useModalBehavior.ts", "web-group/src/hooks/useModalBehavior.ts"]),
    ("api/bonuses.ts", ["web-shop/src/api/bonuses.ts", "web-group/src/api/bonuses.ts"]),
    ("components/cabinet/TelegramLoginWidget.tsx", ["web-shop/src/components/cabinet/TelegramLoginWidget.tsx", "web-group/src/components/cabinet/TelegramLoginWidget.tsx"]),
    ("components/cabinet/OrdersHistoryTab.tsx", ["web-shop/src/components/cabinet/OrdersHistoryTab.tsx", "web-group/src/components/cabinet/OrdersHistoryTab.tsx"]),
    ("components/cabinet/LoyaltyBonusTab.tsx", ["web-shop/src/components/cabinet/LoyaltyBonusTab.tsx", "web-group/src/components/cabinet/LoyaltyBonusTab.tsx"]),
    ("components/cabinet/PhoneAuthView.tsx", ["web-shop/src/components/cabinet/PhoneAuthView.tsx", "web-group/src/components/cabinet/PhoneAuthView.tsx"]),
    ("components/cabinet/ProfileSettingsTab.tsx", ["web-shop/src/components/cabinet/ProfileSettingsTab.tsx", "web-group/src/components/cabinet/ProfileSettingsTab.tsx"]),
    ("components/ui/UserAvatar.tsx", ["web-shop/src/components/ui/UserAvatar.tsx", "web-group/src/components/ui/UserAvatar.tsx"]),
]


def check_sync() -> list[str]:
    diffs = []
    for src_rel, targets in SHARED_MAPPINGS:
        src_path = SHARED_DIR / src_rel
        if not src_path.is_file():
            diffs.append(f"Джерело не знайдено: web-shared/{src_rel}")
            continue

        for tgt_rel in targets:
            tgt_path = ROOT / tgt_rel
            if not tgt_path.is_file():
                diffs.append(f"Файл відсутній: {tgt_rel}")
                continue

            if not filecmp.cmp(src_path, tgt_path, shallow=False):
                diffs.append(f"Розбіжність: {tgt_rel} відрізняється від web-shared/{src_rel}")

    return diffs


def do_sync() -> None:
    synced_count = 0
    for src_rel, targets in SHARED_MAPPINGS:
        src_path = SHARED_DIR / src_rel
        if not src_path.is_file():
            print(f"⚠️ Пропущено (не знайдено): web-shared/{src_rel}")
            continue

        for tgt_rel in targets:
            tgt_path = ROOT / tgt_rel
            tgt_path.parent.mkdir(parents=True, exist_ok=True)
            if not tgt_path.is_file() or not filecmp.cmp(src_path, tgt_path, shallow=False):
                shutil.copy2(src_path, tgt_path)
                print(f"  • Оновлено {tgt_rel} <- web-shared/{src_rel}")
                synced_count += 1

    print(f"✅ Синхронізацію завершено (оновлено файлів: {synced_count})")


def main() -> int:
    parser = argparse.ArgumentParser(description="Синхронізація shared коду для web-додатків")
    parser.add_argument("--check", action="store_true", help="Лише перевірити розбіжності без перезапису")
    args = parser.parse_args()

    if args.check:
        diffs = check_sync()
        if diffs:
            print("❌ Знайдено розбіжності між сайтами та web-shared:")
            for d in diffs:
                print(f"  {d}")
            return 1
        print("✅ Усі спільні модулі сайтів синхронізовані з web-shared!")
        return 0

    do_sync()
    return 0


if __name__ == "__main__":
    sys.exit(main())
