import { useState } from "react";
import {
  useAdminUsers,
  useUpdateAdminUser,
  useDeleteAdminUser,
  useBonusAnalytics,
} from "@/api/queries";
import type { AdminUser, Location } from "@/api/types";
import { EmptyState, ErrorBox, Spinner } from "@/components/ui";
import { ManagerModal } from "./ManagerModal";
import { hapticNotify, showConfirm } from "@/telegram/sdk";
import { BonusAnalyticsCard } from "./users/BonusAnalyticsCard";
import { UserCard } from "./users/UserCard";
import { UserSearchForm } from "./users/UserSearchForm";

export function UsersTab({
  locations = [],
  isSuperAdmin = false,
}: {
  locations?: Location[];
  isSuperAdmin?: boolean;
}) {
  const [searchInput, setSearchInput] = useState("");
  const [query, setQuery] = useState("");
  const { data: users = [], isPending, error } = useAdminUsers(query);
  const { data: bonusStats } = useBonusAnalytics();
  const [staffModalUser, setStaffModalUser] = useState<AdminUser | null>(null);

  const updateUser = useUpdateAdminUser();
  const deleteUser = useDeleteAdminUser();

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    setQuery(searchInput.trim());
  };

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-base font-bold">База клієнтів ({users.length})</h2>
        <p className="text-xs opacity-60">
          Пошук за номером телефону, ім'ям або Telegram ID, бонуси та керування клієнтами
        </p>
      </div>

      {/* Аналітика бонусного фонду URBAN CLUB (для суперадміна) */}
      {isSuperAdmin && bonusStats && <BonusAnalyticsCard bonusStats={bonusStats} />}

      {/* Пошук за номером телефону */}
      <UserSearchForm
        searchInput={searchInput}
        setSearchInput={setSearchInput}
        onSubmit={handleSearch}
        onClear={() => {
          setSearchInput("");
          setQuery("");
        }}
      />

      {isPending ? (
        <Spinner />
      ) : error ? (
        <ErrorBox message={error.message} />
      ) : users.length === 0 ? (
        <EmptyState
          icon="👤"
          title="Користувачів не знайдено"
          hint="Спробуйте змінити критерії пошуку"
        />
      ) : (
        <div className="space-y-3">
          {users.map((u) => (
            <UserCard
              key={u.id}
              user={u}
              isSuperAdmin={isSuperAdmin}
              onToggleBlock={async () => {
                const action = u.is_blocked ? "розблокувати" : "заблокувати";
                const confirmed = await showConfirm(
                  `Ви впевнені, що хочете ${action} користувача ${u.full_name}?`,
                );
                if (confirmed) {
                  updateUser.mutate({ userId: u.id, payload: { is_blocked: !u.is_blocked } });
                }
              }}
              onTogglePhoneVerified={async () => {
                const action = u.is_phone_verified
                  ? "зняти верифікацію телефону"
                  : "встановити верифікацію телефону";
                const message = `Ви впевнені, що хочете ${action} для клієнта ${u.full_name}? ${
                  u.is_phone_verified
                    ? "Клієнт зможе самостійно змінити свій номер у профілі."
                    : ""
                }`;
                const confirmed = await showConfirm(message);
                if (confirmed) {
                  updateUser.mutate({
                    userId: u.id,
                    payload: { is_phone_verified: !u.is_phone_verified },
                  });
                }
              }}
              onSaveNote={(note) => {
                updateUser.mutate({ userId: u.id, payload: { admin_note: note } });
              }}
              onAdjustBonuses={(adjustment, reason) => {
                updateUser.mutate({
                  userId: u.id,
                  payload: {
                    bonus_adjustment: adjustment,
                    bonus_adjustment_reason: reason,
                  },
                });
              }}
              onSetBonusBalance={(balance, reason) => {
                updateUser.mutate({
                  userId: u.id,
                  payload: {
                    bonus_balance: balance,
                    bonus_adjustment_reason: reason,
                  },
                });
              }}
              onDelete={
                isSuperAdmin
                  ? async () => {
                      const confirmed = await showConfirm(
                        `Видалити користувача ${u.full_name} (${u.phone})? Цю дію не можна скасувати.`,
                        "Видалення клієнта",
                      );
                      if (confirmed) {
                        deleteUser.mutate(u.id, {
                          onSuccess: () => hapticNotify("success"),
                          onError: () => hapticNotify("error"),
                        });
                      }
                    }
                  : undefined
              }
              onPromoteToStaff={isSuperAdmin ? () => setStaffModalUser(u) : undefined}
              isUpdating={updateUser.isPending}
              isDeleting={deleteUser.isPending}
            />
          ))}
        </div>
      )}

      {isSuperAdmin && staffModalUser && (
        <ManagerModal
          manager={null}
          initialUser={staffModalUser}
          locations={locations}
          onClose={() => setStaffModalUser(null)}
        />
      )}
    </div>
  );
}
