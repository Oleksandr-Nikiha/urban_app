import { useEffect, useState } from "react";
import {
  addItemsToOrder,
  authByPin,
  createPosOrder,
  fetchStaffList,
  onPosUnauthorized,
  setPosAuthToken,
  updateOrderStatus,
} from "./api/client";
import { ActiveOrdersView } from "./components/ActiveOrdersView";
import { MenuPane } from "./components/MenuPane";
import { OrderCart } from "./components/OrderCart";
import { PaymentModal } from "./components/PaymentModal";
import { PinLockScreen } from "./components/PinLockScreen";
import { PosHeader } from "./components/PosHeader";
import { ProductModal } from "./components/ProductModal";
import { RegisterCustomerModal } from "./components/RegisterCustomerModal";
import { ShiftModal } from "./components/ShiftModal";
import { useCustomerLoyalty } from "./hooks/useCustomerLoyalty";
import { usePosCart } from "./hooks/usePosCart";
import { usePosMenu } from "./hooks/usePosMenu";
import { usePosOrders } from "./hooks/usePosOrders";
import { useSoundSetting } from "./hooks/useSoundSetting";
import type { PosOrder, Product, StaffListItem, StaffMember } from "./types";
import { toOrderItems } from "./utils/orderItems";

export function App() {
  // Staff & Lock
  const [staffList, setStaffList] = useState<StaffListItem[]>([]);
  const [currentStaff, setCurrentStaff] = useState<StaffMember | null>(null);
  const [isLocked, setIsLocked] = useState<boolean>(true);

  // Active location: 1 - Pizza & Sushi, 2 - Bakery & Cafe
  const [locationId, setLocationId] = useState<number>(1);
  const [activeTab, setActiveTab] = useState<"terminal" | "orders">("terminal");
  const [mobileTab, setMobileTab] = useState<"menu" | "cart">("menu");

  const [isShiftModalOpen, setIsShiftModalOpen] = useState(false);

  // Sound notifications
  const { soundEnabled, toggleSound } = useSoundSetting();

  // Order draft: fulfillment, table, comment and the order being appended to
  const [fulfillmentType, setFulfillmentType] = useState<"dine_in" | "pickup">("dine_in");
  const [tableNumber, setTableNumber] = useState<string>("1");
  const [orderComment, setOrderComment] = useState("");
  const [appendingOrderId, setAppendingOrderId] = useState<number | null>(null);

  // Modals
  const [modalProduct, setModalProduct] = useState<Product | null>(null);
  const [paymentMethod, setPaymentMethod] = useState<"cash" | "card" | null>(null);

  // Cart, customer loyalty, menu, orders and shift
  const cart = usePosCart();
  const loyalty = useCustomerLoyalty(cart.totalSum);
  const menu = usePosMenu(locationId, isLocked);
  const { orders, shiftData, loadOrders, loadShift } = usePosOrders(locationId, isLocked, soundEnabled);

  // 1. Initial staff load
  // Сервер відхилив токен (сесію завершено адміном або минув строк) — блокуємо екран,
  // працівник входить PIN-кодом заново.
  useEffect(() => {
    onPosUnauthorized(() => setIsLocked(true));
    return () => onPosUnauthorized(null);
  }, []);

  useEffect(() => {
    fetchStaffList()
      .then((list) => {
        setStaffList(list);
      })
      .catch((err) => console.error("Error loading staff:", err));
  }, []);

  // Handle staff login
  const handlePinSuccess = (staff: StaffMember, token: string) => {
    setPosAuthToken(token);
    setCurrentStaff(staff);
    if (staff.location_id) {
      setLocationId(staff.location_id);
    }
    setIsLocked(false);
  };

  // Product selection: direct add if no custom options, or open modal
  const handleSelectProduct = (product: Product) => {
    const hasMultipleVariants = product.variants && product.variants.length > 1;
    const hasOptions = product.option_groups && product.option_groups.length > 0;

    if (!hasMultipleVariants && !hasOptions && product.variants.length === 1) {
      // Add directly
      cart.addToCart(product, product.variants[0], [], 1);
    } else {
      setModalProduct(product);
    }
  };

  const handleClearCart = () => {
    cart.clearItems();
    loyalty.clearCustomer();
    setOrderComment("");
  };

  // Send Dine-in order directly to kitchen without payment
  const handleSendDineInToKitchen = async () => {
    if (cart.cartItems.length === 0) return;
    try {
      const payload = {
        location_id: locationId,
        fulfillment_type: "dine_in" as const,
        table_number: tableNumber || "1",
        staff_id: currentStaff?.id,
        staff_name: currentStaff?.staff_name || "Персонал",
        customer_phone: loyalty.customer?.phone || (loyalty.customerQuery ? loyalty.customerQuery : undefined),
        customer_name: loyalty.customer?.first_name || undefined,
        payment_method: "pending" as const,
        bonus_spent: 0,
        comment: orderComment || undefined,
        items: toOrderItems(cart.cartItems),
      };

      await createPosOrder(payload);
      handleClearCart();
      setMobileTab("menu");
      loadOrders(false);
      loadShift();
      setActiveTab("orders");
    } catch (err: any) {
      alert(err.message || "Не вдалося відправити замовлення");
    }
  };

  // Append items to existing open table order
  const handleAppendConfirm = async () => {
    if (!appendingOrderId || cart.cartItems.length === 0) return;
    try {
      await addItemsToOrder(appendingOrderId, toOrderItems(cart.cartItems));
      handleClearCart();
      setAppendingOrderId(null);
      setMobileTab("menu");
      loadOrders(false);
      setActiveTab("orders");
    } catch (err: any) {
      alert(err.message || "Не вдалося додати позиції");
    }
  };

  const handleStartAppend = (order: PosOrder) => {
    setAppendingOrderId(order.id);
    setTableNumber(order.table_number || "1");
    setFulfillmentType("dine_in");
    cart.clearItems();
    setActiveTab("terminal");
    setMobileTab("menu");
  };

  // Payment confirmation (Takeaway)
  const handleConfirmOrder = async (discountPercent: number = 0) => {
    if (!paymentMethod) return;

    const payload = {
      location_id: locationId,
      fulfillment_type: fulfillmentType,
      table_number: fulfillmentType === "dine_in" ? tableNumber : undefined,
      staff_id: currentStaff?.id,
      staff_name: currentStaff?.staff_name || "Персонал",
      customer_phone: loyalty.customer?.phone || (loyalty.customerQuery ? loyalty.customerQuery : undefined),
      customer_name: loyalty.customer?.first_name || undefined,
      payment_method: paymentMethod,
      bonus_spent: loyalty.bonusSpent,
      discount_percent: discountPercent,
      comment: orderComment || undefined,
      items: toOrderItems(cart.cartItems),
    };

    await createPosOrder(payload);
    handleClearCart();
    setMobileTab("menu");
    loadOrders(false);
    loadShift();
  };

  const handleStatusChange = async (orderId: number, statusVal: string) => {
    await updateOrderStatus(orderId, statusVal);
    loadOrders(false);
  };

  return (
    <div className="flex flex-col h-screen w-screen bg-[#0B0D11] text-[#F1F5F9] overflow-hidden select-none">
      {/* PIN Lockscreen overlay if locked */}
      {isLocked && (
        <PinLockScreen
          staffList={staffList}
          onSuccess={handlePinSuccess}
          onAuth={authByPin}
        />
      )}

      {/* POS Top Header */}
      {currentStaff && (
        <PosHeader
          currentLocationId={locationId}
          onLocationChange={(id) => {
            setLocationId(id);
            cart.clearItems();
          }}
          staff={currentStaff}
          activeOrdersCount={orders.filter((o) => o.status === "in_progress" || o.status === "ready").length}
          activeTab={activeTab}
          onTabChange={setActiveTab}
          onLock={() => setIsLocked(true)}
          shiftData={shiftData}
          onOpenShiftModal={() => setIsShiftModalOpen(true)}
          soundEnabled={soundEnabled}
          onToggleSound={toggleSound}
        />
      )}

      {/* Main Workspace */}
      <div className="flex-1 flex overflow-hidden">
        {activeTab === "terminal" ? (
          <>
            {/* Left Menu Area: visible on desktop, or on mobile when mobileTab === 'menu' */}
            <MenuPane
              mobileTab={mobileTab}
              categories={menu.categories}
              selectedCategoryId={menu.selectedCategoryId}
              onSelectCategory={menu.setSelectedCategoryId}
              searchQuery={menu.searchQuery}
              onSearchChange={menu.setSearchQuery}
              loadingMenu={menu.loadingMenu}
              products={menu.displayedProducts}
              onSelectProduct={handleSelectProduct}
              cartTotalCount={cart.totalCount}
              cartTotalSum={cart.totalSum}
              appendingOrderId={appendingOrderId}
              onOpenCart={() => setMobileTab("cart")}
            />

            {/* Right Cart Drawer: visible on desktop, or on mobile when mobileTab === 'cart' */}
            <div
              className={`h-full ${
                mobileTab === "menu" ? "hidden lg:flex" : "flex w-full lg:w-auto"
              }`}
            >
              <OrderCart
                items={cart.cartItems}
                onUpdateQty={cart.updateQty}
                onRemoveItem={cart.removeItem}
                onClearCart={() => {
                  handleClearCart();
                  setAppendingOrderId(null);
                  setMobileTab("menu");
                }}
                fulfillmentType={fulfillmentType}
                onFulfillmentTypeChange={setFulfillmentType}
                tableNumber={tableNumber}
                onTableNumberChange={setTableNumber}
                customer={loyalty.customer}
                customerQuery={loyalty.customerQuery}
                onCustomerQueryChange={loyalty.setCustomerQuery}
                onLookupCustomer={loyalty.lookup}
                onOpenRegisterCustomer={loyalty.openRegisterModal}
                onClearCustomer={loyalty.clearCustomer}
                bonusSpent={loyalty.bonusSpent}
                onToggleBonus={loyalty.toggleBonus}
                orderComment={orderComment}
                onOrderCommentChange={setOrderComment}
                onStartPayment={(m) => setPaymentMethod(m)}
                onSendToKitchen={handleSendDineInToKitchen}
                appendingOrderId={appendingOrderId}
                onAppendConfirm={handleAppendConfirm}
                onCancelAppend={() => {
                  setAppendingOrderId(null);
                  handleClearCart();
                }}
                onBackToMenu={() => setMobileTab("menu")}
              />
            </div>
          </>
        ) : (
          /* Active Orders & KDS Board */
          <ActiveOrdersView
            orders={orders}
            staffName={currentStaff?.staff_name}
            staffList={staffList}
            onRefresh={() => loadOrders(false)}
            onUpdateStatus={handleStatusChange}
            onAppendToOrder={handleStartAppend}
          />
        )}
      </div>

      {/* Product Customization Modal */}
      {modalProduct && (
        <ProductModal
          product={modalProduct}
          onClose={() => setModalProduct(null)}
          onAddToCart={cart.addToCart}
        />
      )}

      {/* Payment Confirmation Modal */}
      {paymentMethod && (
        <PaymentModal
          method={paymentMethod}
          totalAmount={Math.max(0, cart.totalSum - loyalty.bonusSpent)}
          tableNumber={tableNumber}
          fulfillmentType={fulfillmentType}
          onClose={() => setPaymentMethod(null)}
          onConfirm={handleConfirmOrder}
        />
      )}

      {/* Shift Management Modal */}
      {isShiftModalOpen && currentStaff && (
        <ShiftModal
          locationId={locationId}
          currentStaff={currentStaff}
          shiftData={shiftData}
          onClose={() => setIsShiftModalOpen(false)}
          onRefreshShift={() => {
            loadShift();
            loadOrders(false);
          }}
        />
      )}

      {/* Guest Registration Modal */}
      <RegisterCustomerModal
        isOpen={loyalty.isRegisterCustomerModalOpen}
        initialPhone={loyalty.registerInitialPhone}
        onClose={loyalty.closeRegisterModal}
        onSuccess={loyalty.onCustomerRegistered}
      />
    </div>
  );
}
