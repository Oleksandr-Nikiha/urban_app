/**
 * Контракт «API ↔ фронтенд». Типи в schema.d.ts генеруються з OpenAPI-схеми FastAPI, а тут компілятор
 * звіряє з ними ручні типи застосунків. Якщо бекенд перейменував чи прибрав поле, змінив його тип,
 * а фронтенд надсилає те, чого API не приймає, `npm run check` падає з точним місцем розбіжності.
 *
 *   Serves<Відповідь API, Тип фронтенду>   відповідь, яку віддає API, має підходити під тип, що її читає
 *   Accepts<Тип фронтенду, Тіло API>       те, що збирає фронтенд, має підходити під тіло, яке приймає API
 *
 * Додаючи в застосунок тип, що описує відповідь чи тіло запиту, додайте сюди рядок.
 * Перевірка має сенс лише для типів, які справді використовуються в запитах: не тримайте «про запас».
 *
 * Оновити схему: з кореня репозиторію `scripts/generate_api_types.sh`.
 */

import type { components } from "./schema.d.ts";
import type * as Admin from "../web-admin/src/api/types.ts";
import type * as Pos from "../web-pos/src/types/index.ts";
import type * as SharedCatalog from "../web-shared/types/catalog.ts";
import type * as SharedOrder from "../web-shared/types/order.ts";
import type * as SharedUser from "../web-shared/types/user.ts";
import type * as Tma from "../frontend/src/api/types.ts";

type Schemas = components["schemas"];

/**
 * Pydantic завжди серіалізує поля з дефолтами, тож у реальній відповіді вони є, хоча в OpenAPI позначені
 * необов'язковими (`icon?: string | null`). Для відповідей знімаємо необов'язковість рекурсивно, `null` лишається.
 * Тіла запитів (`ApiIn`) порівнюємо як є: там необов'язковість справжня.
 */
type DeepRequired<T> = T extends readonly (infer U)[]
  ? DeepRequired<U>[]
  : T extends object
    ? { [K in keyof T]-?: DeepRequired<T[K]> }
    : T;

type Api = { [K in keyof Schemas]: DeepRequired<Schemas[K]> };
type ApiIn = Schemas;

type Serves<A extends T, T> = A;
type Accepts<T extends A, A> = T;

/** Повна рівність двох типів (для enum-подібних юніонів, які мають збігатися в обидва боки). */
type Same<A, B> = [A] extends [B] ? ([B] extends [A] ? true : never) : never;
type AssertTrue<T extends true> = T;


// --- Telegram Mini App (frontend)
// У Mini App лише клієнтські типи; адмінка живе у web-admin.
export type TmaContract = [
  Serves<Api["CategoryOut"], Tma.Category>,
  Serves<Api["ProductListItemOut"], Tma.ProductListItem>,
  Serves<Api["ProductVariantOut"], Tma.ProductVariant>,
  Serves<Api["OptionItemOut"], Tma.OptionItem>,
  Serves<Api["OptionGroupOut"], Tma.OptionGroup>,
  Serves<Api["ProductDetailOut"], Tma.ProductDetail>,
  Serves<Api["UserOut"], Tma.User>,
  Serves<Api["CartItemOptionOut"], Tma.CartItemOption>,
  Serves<Api["CartItemOut"], Tma.CartItem>,
  Serves<Api["CartOut"], Tma.Cart>,
  Serves<Api["LocationOut"], Tma.Location>,
  Serves<Api["OrderItemOptionOut"], Tma.OrderItemOption>,
  Serves<Api["OrderItemOut"], Tma.OrderItem>,
  Serves<Api["OrderGroupOut"], Tma.OrderGroup>,
  Serves<Api["OrderOut"], Tma.Order>,
  Serves<Api["RepeatOrderOut"], Tma.RepeatOrderResponse>,
  Serves<Api["AdminMeOut"], Tma.AdminMe>,
  Serves<Api["DeliveryAddressOut"], Tma.DeliveryAddress>,
  Serves<Api["BonusTransactionOut"], Tma.BonusTransaction>,
  Accepts<Tma.UserUpdatePayload, ApiIn["UserUpdateIn"]>,
  Accepts<Tma.RegisterPayload, ApiIn["RegisterIn"]>,
  Accepts<Tma.OptionSelection, ApiIn["OptionSelectionIn"]>,
  Accepts<Tma.OrderCreatePayload, ApiIn["OrderCreateIn"]>,
];

// --- Веб-адмінка (web-admin)
export type AdminContract = [
  Serves<Api["CategoryOut"], Admin.Category>,
  Serves<Api["ProductListItemOut"], Admin.ProductListItem>,
  Serves<Api["ProductVariantOut"], Admin.ProductVariant>,
  Serves<Api["OptionItemOut"], Admin.OptionItem>,
  Serves<Api["OptionGroupOut"], Admin.OptionGroup>,
  Serves<Api["ProductDetailOut"], Admin.ProductDetail>,
  Serves<Api["UserOut"], Admin.User>,
  Serves<Api["LocationOut"], Admin.Location>,
  Serves<Api["AdminMeOut"], Admin.AdminMe>,
  Serves<Api["ManagerOut"], Admin.Manager>,
  Serves<Api["ManagerPinOut"], Admin.ManagerPinResult>,
  Serves<Api["CategoryAdminOut"], Admin.AdminCategory>,
  Serves<Api["VariantAdminOut"], Admin.AdminVariant>,
  Serves<Api["ProductOptionGroupAdminOut"], Admin.ProductOptionGroupAdmin>,
  Serves<Api["ProductAdminOut"], Admin.AdminProduct>,
  Serves<Api["OptionGroupAdminOut"], Admin.AdminOptionGroup>,
  Serves<Api["OptionGroupItemAdminOut"], Admin.AdminOptionGroupItem>,
  Serves<Api["VariantSelectorOut"], Admin.VariantSelectorChoice>,
  Serves<Api["LocationDeliveryAdminOut"], Admin.LocationDeliverySettings>,
  Serves<Api["DeliveryAddressOut"], Admin.DeliveryAddress>,
  Serves<Api["AdminDeliveryAddressOut"], Admin.AdminDeliveryAddress>,
  Serves<Api["AdminUserOut"], Admin.AdminUser>,
  Serves<Api["BonusAnalyticsSummary"], Admin.BonusAnalytics>,
  Serves<Api["BonusTransactionOut"], Admin.BonusTransaction>,
  Serves<Api["AdminOrderItemOptionOut"], Admin.AdminOrderItemOption>,
  Serves<Api["AdminOrderItemOut"], Admin.AdminOrderItem>,
  Serves<Api["AdminOrderGroupOut"], Admin.AdminOrderGroup>,
  Serves<Api["AdminOrderListItemOut"], Admin.AdminOrderListItem>,
  Serves<Api["AdminOrderDetailOut"], Admin.AdminOrderDetail>,
  Serves<Api["AnalyticsKPI"], Admin.AnalyticsKPI>,
  Serves<Api["AnalyticsStatusBreakdown"], Admin.AnalyticsStatusBreakdown>,
  Serves<Api["AnalyticsFulfillmentBreakdown"], Admin.AnalyticsFulfillmentBreakdown>,
  Serves<Api["AnalyticsPaymentBreakdown"], Admin.AnalyticsPaymentBreakdown>,
  Serves<Api["AnalyticsLocationBreakdown"], Admin.AnalyticsLocationBreakdown>,
  Serves<Api["AnalyticsDynamicsPoint"], Admin.AnalyticsDynamicsPoint>,
  Serves<Api["AnalyticsSummaryOut"], Admin.AnalyticsSummary>,
  Serves<Api["AnalyticsTopProductOut"], Admin.AnalyticsTopProduct>,
  Serves<Api["BroadcastOut"], Admin.Broadcast>,
  Serves<Api["BroadcastRecipientsCountOut"], Admin.BroadcastRecipientsCount>,
  Accepts<Admin.ManagerCreatePayload, ApiIn["ManagerCreateIn"]>,
  Accepts<Admin.ManagerUpdatePayload, ApiIn["ManagerUpdateIn"]>,
  Accepts<Admin.CategoryCreatePayload, ApiIn["CategoryCreateIn"]>,
  Accepts<Admin.CategoryUpdatePayload, ApiIn["CategoryUpdateIn"]>,
  Accepts<Admin.VariantCreatePayload, ApiIn["VariantCreateIn"]>,
  Accepts<Admin.VariantUpdatePayload, ApiIn["VariantUpdateIn"]>,
  Accepts<Admin.ProductCreatePayload, ApiIn["ProductCreateIn"]>,
  Accepts<Admin.ProductUpdatePayload, ApiIn["ProductUpdateIn"]>,
  Accepts<Admin.OptionGroupCreatePayload, ApiIn["OptionGroupCreateIn"]>,
  Accepts<Admin.OptionGroupUpdatePayload, ApiIn["OptionGroupUpdateIn"]>,
  Accepts<Admin.OptionGroupItemCreatePayload, ApiIn["OptionGroupItemCreateIn"]>,
  Accepts<Admin.OptionGroupItemUpdatePayload, ApiIn["OptionGroupItemUpdateIn"]>,
  Accepts<Admin.ProductOptionGroupAttachPayload, ApiIn["ProductOptionGroupAttachIn"]>,
  Accepts<Admin.ProductOptionGroupUpdatePayload, ApiIn["ProductOptionGroupUpdateIn"]>,
  Accepts<Admin.BulkAvailabilityPayload, ApiIn["BulkAvailabilityIn"]>,
  Accepts<Admin.BulkOptionGroupPayload, ApiIn["BulkOptionGroupActionIn"]>,
  Accepts<Admin.LocationDeliveryUpdatePayload, ApiIn["LocationDeliveryUpdateIn"]>,
  Accepts<Admin.DeliveryAddressCreatePayload, ApiIn["DeliveryAddressCreateIn"]>,
  Accepts<Admin.DeliveryAddressUpdatePayload, ApiIn["DeliveryAddressUpdateIn"]>,
  Accepts<Admin.AdminUserUpdatePayload, ApiIn["AdminUserUpdateIn"]>,
  Accepts<Admin.AdminOrderUpdatePayload, ApiIn["AdminOrderUpdateIn"]>,
  Accepts<Admin.BroadcastCreatePayload, ApiIn["BroadcastCreateIn"]>,
];

export type AdminEnums = [
  AssertTrue<Same<Admin.StaffRole, Api["ManagerOut"]["role"]>>,
  AssertTrue<Same<Admin.StaffRole, ApiIn["ManagerCreateIn"]["role"]>>,
  AssertTrue<Same<Admin.BroadcastSegment, Api["BroadcastOut"]["segment"]>>,
  AssertTrue<Same<Admin.BroadcastSegment, ApiIn["BroadcastCreateIn"]["segment"]>>,
  AssertTrue<Same<Admin.Broadcast["status"], Api["BroadcastOut"]["status"]>>,
];

// --- POS-термінал (web-pos)
// Не покриті: PosOrder, PosShift, PosCashOperation, PosOrderItemDetail. Їхні ендпоінти
// (/pos/orders, /pos/shifts) віддають словники без response_model, тож у OpenAPI їх немає.
export type PosContract = [
  Serves<Api["PosStaffMemberOut"], Pos.StaffMember>,
  Serves<Api["PosStaffPublicOut"], Pos.StaffListItem>,
  Serves<Api["PosAuthOut"], Pos.PosAuthResponse>,
  Serves<Api["PosCustomerLookupOut"], Pos.CustomerData>,
  Serves<Api["PosCustomerRegisterOut"], Pos.PosCustomerRegisterResponse>,
  Serves<Api["PosMenuCategoryOut"], Pos.Category>,
  Serves<Api["PosMenuProductOut"], Pos.Product>,
  Serves<Api["PosMenuVariantOut"], Pos.ProductVariant>,
  Serves<Api["PosMenuOptionGroupOut"], Pos.OptionGroup>,
  Serves<Api["PosMenuOptionItemOut"], Pos.OptionItem>,
  Accepts<Pos.PosPinAuthPayload, ApiIn["PosPinAuthIn"]>,
  Accepts<Pos.PosCustomerRegisterPayload, ApiIn["PosCustomerRegisterIn"]>,
  Accepts<Pos.PosOrderItemPayload, ApiIn["PosOrderItemIn"]>,
  Accepts<Pos.CreateOrderPayload, ApiIn["PosOrderCreateIn"]>,
  Accepts<Pos.PosAddItemsPayload, ApiIn["PosAddItemsIn"]>,
  Accepts<Pos.PosCloseTablePayload, ApiIn["PosCloseTableIn"]>,
  Accepts<Pos.PosOrderCancelPayload, ApiIn["PosOrderCancelIn"]>,
  Accepts<Pos.PosOrderItemUpdateQtyPayload, ApiIn["PosOrderItemUpdateQtyIn"]>,
  Accepts<Pos.PosShiftOpenPayload, ApiIn["PosShiftOpenIn"]>,
  Accepts<Pos.PosCashOperationPayload, ApiIn["PosShiftCashOpIn"]>,
  Accepts<Pos.PosShiftClosePayload, ApiIn["PosShiftCloseIn"]>,
];

// --- Сайти закладів (web-shop, web-group): web-shared/types
export type SharedCatalogContract = [
  Serves<Api["CategoryOut"], SharedCatalog.Category>,
  Serves<Api["ProductListItemOut"], SharedCatalog.ProductListItem>,
  Serves<Api["ProductVariantOut"], SharedCatalog.ProductVariant>,
  Serves<Api["ProductDetailOut"], SharedCatalog.ProductDetail>,
  Serves<Api["OptionItemOut"], SharedCatalog.ProductOptionItem>,
  Serves<Api["OptionGroupOut"], SharedCatalog.ProductOptionGroup>,
  Serves<Api["DeliveryAddressOut"], SharedCatalog.DeliveryAddress>,
];

export type SharedOrderContract = [
  Serves<Api["OrderItemOptionOut"], SharedOrder.OrderItemOptionOut>,
  Serves<Api["OrderItemOut"], SharedOrder.OrderItemOut>,
  Serves<Api["OrderGroupOut"], SharedOrder.OrderGroupOut>,
  Serves<Api["OrderOut"], SharedOrder.OrderOut>,
  Serves<Api["CaptchaConfigOut"], SharedOrder.CaptchaConfig>,
  Serves<Api["RepeatOrderOut"], SharedOrder.RepeatOrderResponse>,
  Accepts<SharedOrder.WebOrderItemPayload, ApiIn["WebOrderItemIn"]>,
  Accepts<SharedOrder.WebOrderCreatePayload, ApiIn["WebOrderCreateIn"]>,
  Accepts<SharedOrder.RepeatOrderPayload, ApiIn["RepeatOrderIn"]>,
];

export type SharedUserContract = [
  Serves<Api["UserOut"], SharedUser.UserOut>,
  Serves<Api["BonusTransactionOut"], SharedUser.BonusTransaction>,
  Accepts<SharedUser.TelegramWidgetAuthPayload, ApiIn["TelegramWidgetAuthIn"]>,
  Accepts<SharedUser.WebProfileUpdatePayload, ApiIn["WebProfileUpdateIn"]>,
];
