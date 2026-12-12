'use strict';

// Настройки и общее состояние интерфейса.
const DEMO = new URLSearchParams(location.search).get('demo') === '1';
const STORE_PREFIX = DEMO ? 'jarpyshka-demo-' : 'jarpyshka-';
const view = document.querySelector('#view');

const state = {
    products: [],
    page: 'menu',
    category: 'Все',
    query: '',
    selected: null,
    quantity: 1,
    cart: {},
    orders: [],
    profile: {},
};

const statuses = {
    waiting: 'Ожидает принятия',
    accepted: 'Принят в работу',
    cooking: 'Готовится',
    on_the_way: 'Курьер в пути',
    finished: 'Доставлен',
    rejected: 'Отклонён',
    failed: 'Не удалось доставить',
};

if (DEMO) {
    const banner = document.createElement('div');
    banner.className = 'demo-banner';
    banner.textContent = 'Деморежим · заказы не отправляются';
    document.querySelector('.app').prepend(banner);
}

// Форматирование текста и уведомления.
function money(value) {
    return new Intl.NumberFormat('ru-RU').format(value) + ' ₽';
}

function escapeHtml(value) {
    const replacements = {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
    };

    return String(value ?? '').replace(/[&<>"']/g, character => replacements[character]);
}

let toastTimer;

function showToast(text) {
    const notification = document.querySelector('#toast');
    notification.textContent = text;
    notification.hidden = false;

    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
        notification.hidden = true;
    }, 3200);
}

// Сохранение корзины, заказов и контактов на устройстве.
function saveState() {
    try {
        localStorage.setItem(STORE_PREFIX + 'cart', JSON.stringify(state.cart));
        localStorage.setItem(STORE_PREFIX + 'orders', JSON.stringify(state.orders));
        localStorage.setItem(STORE_PREFIX + 'profile', JSON.stringify(state.profile));
    } catch {
        // Если MAX запрещает localStorage, интерфейс работает без сохранения.
    }
}

function restoreState() {
    try {
        state.cart = JSON.parse(localStorage.getItem(STORE_PREFIX + 'cart')) || {};
        state.orders = JSON.parse(localStorage.getItem(STORE_PREFIX + 'orders')) || [];
        state.profile = JSON.parse(localStorage.getItem(STORE_PREFIX + 'profile')) || {};
    } catch {
        state.cart = {};
        state.orders = [];
        state.profile = {};
    }
}

// Запросы к API. initData проверяет сервер, а не браузер.
function authHeaders() {
    return {
        'X-Max-Init-Data': window.WebApp?.initData || '',
    };
}

async function api(path, options = {}) {
    const response = await fetch(path, {
        ...options,
        headers: {
            ...authHeaders(),
            ...options.headers,
        },
    });

    let data;
    try {
        data = await response.json();
    } catch {
        throw Error('Сервер вернул неожиданный ответ');
    }

    if (!response.ok) {
        if (response.status === 422) {
            throw Error('Проверьте данные заказа');
        }

        const message = typeof data.detail === 'string'
            ? data.detail
            : 'Не удалось выполнить запрос';
        throw Error(message);
    }

    return data;
}

// Каталог и варианты веса.
function findProduct(productId) {
    return state.products.find(product => product.prod_id === Number(productId));
}

function weightLabel(product) {
    if (!product.weight) {
        return product.name;
    }

    if (product.weight >= 1000) {
        return String(product.weight / 1000).replace('.', ',') + ' кг';
    }

    return product.weight + ' г';
}

function nameWithoutWeight(name) {
    return name.replace(/\s*[—–-]\s*\d+(?:[,.]\d+)?\s*кг\s*$/i, '');
}

function productGroupKey(product) {
    if (product.group_id != null) {
        return `group:${product.group_id}`;
    }

    // Совместимость с каталогом, где пироги ещё не имеют group_id.
    if (product.categories.includes('Пироги на заказ')) {
        return 'pie:' + nameWithoutWeight(product.name);
    }

    return `product:${product.prod_id}`;
}

function productVariants(product) {
    return state.products.filter(candidate => (
        productGroupKey(candidate) === productGroupKey(product)
    ));
}

function productGroupName(product) {
    if (productVariants(product).length > 1) {
        return nameWithoutWeight(product.name);
    }

    return product.name;
}

function visibleProducts() {
    const shownGroups = new Set();

    return state.products.filter(product => {
        const matchesCategory = state.category === 'Все'
            || product.categories.includes(state.category);
        const matchesSearch = product.name.toLowerCase().includes(state.query.toLowerCase());

        if (!matchesCategory || !matchesSearch) {
            return false;
        }

        const groupKey = productGroupKey(product);
        if (shownGroups.has(groupKey)) {
            return false;
        }

        shownGroups.add(groupKey);
        return true;
    });
}

// Корзина хранит пары: ID товара → количество.
function cartItems() {
    return Object.entries(state.cart)
        .map(([productId, amount]) => ({
            product: findProduct(productId),
            amount: Number(amount),
        }))
        .filter(item => (
            item.product && Number.isInteger(item.amount) && item.amount > 0
        ));
}

function cartTotal() {
    return cartItems().reduce((sum, item) => sum + item.product.price * item.amount, 0);
}

function cartCount() {
    return cartItems().reduce((sum, item) => sum + item.amount, 0);
}

function addToCart(productId, amount = 1) {
    const product = findProduct(productId);
    if (!product?.is_available) {
        return showToast('Эта позиция сейчас недоступна');
    }

    const currentAmount = Number(state.cart[productId]) || 0;
    state.cart[productId] = Math.min(99, currentAmount + amount);
    saveState();
    showToast('Добавлено в корзину');
    render();
}

function changeCartQuantity(productId, delta) {
    const amount = (Number(state.cart[productId]) || 0) + delta;

    if (amount <= 0) {
        delete state.cart[productId];
    } else {
        state.cart[productId] = Math.min(99, amount);
    }

    saveState();
    render();
}

// Общие элементы разметки.
function productImage(product, large = false) {
    const className = large ? 'hero-image' : 'product-media';

    if (!product.source) {
        return `
            <div class="${className} photo-empty">Фото скоро появится</div>
        `;
    }

    const imageUrl = DEMO
        ? '/' + product.source.split('/').map(encodeURIComponent).join('/')
        : '/product-image/' + product.prod_id;

    return `
        <img
            class="${className}"
            src="${escapeHtml(imageUrl)}"
            alt="${escapeHtml(product.name)}"
            loading="lazy"
        >
    `;
}

function quantityControls(productId, amount, onProductPage = false) {
    const minusAction = onProductPage ? 'detail-minus' : 'minus';
    const plusAction = onProductPage ? 'detail-plus' : 'plus';

    return `
        <div class="quantity">
            <button data-action="${minusAction}" data-id="${productId}" aria-label="Уменьшить количество">−</button>
            <span>${amount}</span>
            <button data-action="${plusAction}" data-id="${productId}" aria-label="Увеличить количество">+</button>
        </div>
    `;
}

function orderTotals() {
    return `
        <div class="totals">
            <div class="row"><span>Блюда</span><span>${money(cartTotal())}</span></div>
            <div class="row"><span>Доставка</span><span>Рассчитает кафе</span></div>
            <div class="row total"><span>За блюда</span><span>${money(cartTotal())}</span></div>
            <p class="delivery-note">Доставка — от 250 ₽. Точную стоимость и время подтвердит кафе.</p>
        </div>
    `;
}

function productCard(product) {
    const variants = productVariants(product);
    const available = variants.some(variant => variant.is_available);
    const minimumPrice = Math.min(...variants.map(variant => variant.price));
    const pricePrefix = variants.length > 1 ? 'от ' : '';

    return `
        <article class="product">
            <button class="product-title" data-product="${product.prod_id}" aria-label="Открыть ${escapeHtml(product.name)}">
                ${productImage(product)}
            </button>
            <div class="product-copy">
                <button class="product-title" data-product="${product.prod_id}">
                    <h3>${escapeHtml(productGroupName(product))}</h3>
                </button>
                <p class="description">${escapeHtml(product.description)}</p>
                <button class="price-button" data-product="${product.prod_id}">
                    <span>${pricePrefix}${money(minimumPrice)}</span>
                    <span>${available ? 'Выбрать' : 'Нет в наличии'}</span>
                </button>
            </div>
        </article>
    `;
}

function cartItemMarkup({ product, amount }) {
    const description = product.is_available
        ? escapeHtml(product.weight ? weightLabel(product) : product.categories.join(', '))
        : 'Сейчас нет в наличии';

    return `
        <article class="cart-item">
            ${productImage(product)}
            <div class="stack">
                <h3>${escapeHtml(product.name)}</h3>
                <p class="muted">${description}</p>
                <div class="row">
                    <strong>${money(product.price * amount)}</strong>
                    ${quantityControls(product.prod_id, amount)}
                </div>
            </div>
        </article>
    `;
}

// Страницы: меню, карточка блюда, корзина и оформление.
function renderMenu() {
    const categories = ['Все', ...new Set(state.products.flatMap(product => product.categories))];
    const categoryButtons = categories.map(category => `
        <button class="${category === state.category ? 'active' : ''}" data-category="${escapeHtml(category)}">
            ${escapeHtml(category)}
        </button>
    `).join('');
    const cards = visibleProducts().map(productCard).join('');
    const cartButton = cartCount() ? `
        <button class="primary cart-bar row" data-page="cart">
            <span>Корзина · ${cartCount()} шт.</span>
            <span>${money(cartTotal())}</span>
        </button>
    ` : '';

    view.innerHTML = `
        <div class="stack">
            <button class="text-button row" data-page="edit-profile" style="text-align:left;color:var(--ink)">
                <strong>${escapeHtml(state.profile.address || 'Укажите адрес доставки')}</strong>
                <span class="accent">Изменить</span>
            </button>
            <p class="muted">Доставка из любимого кафе</p>
        </div>
        <div class="promo">
            <h2>С пылу с жару</h2>
            <p>Любимая выпечка, горячие блюда<br>и напитки к твоему обеду</p>
            <strong class="accent">Выбирай в меню</strong>
        </div>
        <input class="search" id="search" type="search" placeholder="Найти блюдо" aria-label="Поиск блюд" value="${escapeHtml(state.query)}">
        <div class="categories">${categoryButtons}</div>
        <h2>${escapeHtml(state.category === 'Все' ? 'Меню' : state.category)}</h2>
        <div class="products">${cards || '<p class="muted">Ничего не найдено.</p>'}</div>
        ${cartButton}
    `;
}

function renderProduct() {
    const product = findProduct(state.selected);
    if (!product) {
        return navigate('menu');
    }

    const variants = productVariants(product);
    const variantButtons = variants.map(variant => `
        <button data-variant="${variant.prod_id}" class="${variant.prod_id === product.prod_id ? 'active' : ''}">
            ${escapeHtml(weightLabel(variant))}${variant.is_available ? '' : ' · нет'}
        </button>
    `).join('');
    const addButtonLabel = product.is_available
        ? 'Добавить в корзину · ' + money(product.price * state.quantity)
        : 'Сейчас нет в наличии';

    view.innerHTML = `
        <p class="muted">Меню / ${escapeHtml(product.categories.join(', '))}</p>
        ${productImage(product, true)}
        <div class="stack">
            <h1>${escapeHtml(productGroupName(product))}</h1>
            ${product.weight ? `<p class="muted">${escapeHtml(weightLabel(product))}</p>` : ''}
            <p>${escapeHtml(product.description)}</p>
        </div>
        ${variants.length > 1 ? `<div class="variants">${variantButtons}</div>` : ''}
        <div class="row">
            <strong>Количество</strong>
            ${quantityControls(product.prod_id, state.quantity, true)}
        </div>
        <button class="primary" data-action="add-detail" ${product.is_available ? '' : 'disabled'}>${addButtonLabel}</button>
        <button class="text-button" data-page="menu">Вернуться в меню</button>
    `;
}

function renderCart() {
    if (!cartCount()) {
        view.innerHTML = `
            <div class="empty">
                <h1>Корзина пока пуста</h1>
                <p class="muted">Самое время выбрать что-нибудь вкусное.</p>
                <button class="primary" data-page="menu">Открыть меню</button>
            </div>
        `;
        return;
    }

    const hasUnavailableItems = cartItems().some(item => !item.product.is_available);
    const drink = state.products.find(product => (
        product.categories.includes('Напитки') && product.is_available
    ));
    const drinkSuggestion = drink ? `
        <div class="promo">
            <h2>Не забудь про напиток</h2>
            <p>${escapeHtml(drink.name)}</p>
            <button class="price-button" data-add="${drink.prod_id}">
                <span>${money(drink.price)}</span><span>Добавить</span>
            </button>
        </div>
    ` : '';

    view.innerHTML = `
        <h1>Корзина</h1>
        <p class="muted">${cartCount()} шт. на ${money(cartTotal())}</p>
        ${cartItems().map(cartItemMarkup).join('')}
        ${drinkSuggestion}
        ${hasUnavailableItems ? '<p class="error">Удалите недоступные блюда, чтобы продолжить.</p>' : ''}
        ${orderTotals()}
        <button class="primary" data-page="checkout" ${hasUnavailableItems ? 'disabled' : ''}>К оформлению · ${money(cartTotal())}</button>
        <button class="text-button accent" data-page="menu">Добавить ещё что-нибудь</button>
    `;
}

function checkoutHint() {
    if (DEMO) {
        return 'Деморежим: заказ не отправляется в кафе.';
    }
    if (window.WebApp?.initData) {
        return 'Проверьте состав заказа и контактные данные.';
    }
    return 'Для оформления откройте мини-приложение в MAX. Меню и корзина доступны для просмотра в браузере.';
}

function deliveryFields() {
    return `
        <label class="field">
            <span>Адрес доставки</span>
            <input name="address" required maxlength="500" autocomplete="street-address" placeholder="Улица, дом" value="${escapeHtml(state.profile.address || '')}">
        </label>
        <label class="field">
            <span>Номер телефона</span>
            <input name="phone" required type="tel" autocomplete="tel" maxlength="30" placeholder="+7 900 000-00-00" value="${escapeHtml(state.profile.phone || '')}">
        </label>
    `;
}

function renderCheckout() {
    view.innerHTML = `
        <h1>Оформление</h1>
        <form id="checkout">
            ${deliveryFields()}
            <label class="field">
                <span>Комментарий</span>
                <textarea name="comment" maxlength="1000" placeholder="Подъезд, этаж, пожелания">${escapeHtml(state.profile.comment || '')}</textarea>
            </label>
            ${orderTotals()}
            <p class="muted">Оплата при получении. Способ оплаты уточнит кафе.</p>
            <p id="checkout-error" class="error" hidden></p>
            <button class="primary" type="submit" ${cartCount() ? '' : 'disabled'}>Оформить заказ · ${money(cartTotal())}</button>
            <p class="muted small">${checkoutHint()}</p>
        </form>
        ${!cartCount() ? '<button class="secondary" data-page="menu">Сначала выберите блюда</button>' : ''}
    `;
}

// Демо создаёт заказ только в памяти браузера. Обычный режим вызывает API.
function createDemoOrder() {
    return {
        order_id: Date.now(),
        sum: cartTotal(),
        created_at: new Date().toLocaleString('ru-RU'),
        address: state.profile.address,
        status: 'waiting',
    };
}

async function submitOrder(form) {
    const submitButton = form.querySelector('[type=submit]');
    const errorMessage = document.querySelector('#checkout-error');
    errorMessage.hidden = true;

    if (!DEMO && !window.WebApp?.initData) {
        errorMessage.textContent = 'Откройте приложение через бота в MAX для оформления заказа.';
        errorMessage.hidden = false;
        return;
    }

    state.profile = Object.fromEntries(new FormData(form));
    saveState();
    submitButton.disabled = true;
    submitButton.textContent = 'Оформляем…';

    try {
        let savedOrder;
        if (DEMO) {
            savedOrder = createDemoOrder();
        } else {
            const items = cartItems().map(({ product, amount }) => ({
                prod_id: product.prod_id,
                amount,
            }));
            savedOrder = await api('/order', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    ...state.profile,
                    content: { content: items },
                }),
            });
        }

        state.orders.unshift({
            id: savedOrder.order_id,
            sum: savedOrder.sum,
            date: savedOrder.created_at,
            address: savedOrder.address,
            status: savedOrder.status,
        });
        state.cart = {};
        saveState();
        state.selected = savedOrder.order_id;
        navigate('status');
    } catch (error) {
        errorMessage.textContent = error.message;
        errorMessage.hidden = false;
        submitButton.disabled = false;
        submitButton.textContent = 'Оформить заказ · ' + money(cartTotal());
    }
}

function findDemoOrder(orderId) {
    const savedOrder = state.orders.find(order => order.id === Number(orderId));
    if (!savedOrder) {
        throw Error('Заказ не найден');
    }
    return { ...savedOrder, order_id: savedOrder.id };
}

async function renderStatus() {
    view.innerHTML = '<p class="muted loading">Проверяем заказ…</p>';

    try {
        const order = DEMO
            ? findDemoOrder(state.selected)
            : await api('/order/' + Number(state.selected));

        // Ответ мог прийти уже после перехода на другую страницу.
        if (state.page !== 'status') {
            return;
        }

        const steps = ['waiting', 'accepted', 'cooking', 'on_the_way', 'finished'];
        const currentStep = steps.indexOf(order.status);
        const statusLabel = escapeHtml(statuses[order.status] || order.status);
        const timeline = steps.map((status, index) => {
            let className = '';
            if (status === order.status) {
                className = 'current';
            } else if (index < currentStep) {
                className = 'done';
            }
            return `<div class="status-line ${className}">${escapeHtml(statuses[status])}</div>`;
        }).join('');

        view.innerHTML = `
            <h1>Заказ №${order.order_id}</h1>
            <p class="muted">${statusLabel}</p>
            <div class="promo">
                <h2>${statusLabel}</h2>
                <p>${DEMO ? 'Это пример заказа. В кафе ничего не отправлено.' : 'Информация о доставке придёт в чат MAX.'}</p>
            </div>
            <div class="panel">${timeline}</div>
            <div class="panel">
                <span class="muted">Адрес доставки</span>
                <strong>${escapeHtml(order.address)}</strong>
                <p>Блюда: ${money(order.sum)}</p>
            </div>
            <button class="primary" data-action="refresh">Обновить статус</button>
            <button class="text-button" data-page="menu">Вернуться в меню</button>
        `;
    } catch (error) {
        if (state.page === 'status') {
            view.innerHTML = `
                <p class="error">${escapeHtml(error.message)}</p>
                <button class="secondary" data-page="orders">К списку заказов</button>
            `;
        }
    }
}

function renderOrders() {
    const orders = state.orders.map(order => `
        <button class="order-card" data-order="${Number(order.id)}">
            <strong>Заказ №${Number(order.id)}</strong>
            <span>${money(order.sum)}</span>
            <span class="muted">${escapeHtml(order.date)}</span>
        </button>
    `).join('');

    view.innerHTML = `
        <h1>Заказы</h1>
        <p class="muted">Заказы, оформленные на этом устройстве</p>
        ${orders || `
            <div class="empty">
                <p>Заказов пока нет</p>
                <button class="primary" data-page="menu">Выбрать блюда</button>
            </div>
        `}
    `;
}

function renderProfileEditor() {
    view.innerHTML = `
        <h1>Данные доставки</h1>
        <form id="edit-profile">
            ${deliveryFields()}
            <button class="primary" type="submit">Сохранить</button>
        </form>
    `;
}

function renderProfile() {
    view.innerHTML = `
        <h1>Профиль</h1>
        <div class="panel">
            <span class="muted">Адрес</span>
            <p>${escapeHtml(state.profile.address || 'Ещё не указан')}</p>
            <span class="muted">Телефон</span>
            <p>${escapeHtml(state.profile.phone || 'Ещё не указан')}</p>
        </div>
        <button class="primary" data-page="edit-profile">Изменить данные</button>
    `;
}

// Навигация выбирает, какую страницу нарисовать в #view.
let profileReturnPage = 'profile';

function navigate(page) {
    if (page === 'edit-profile') {
        profileReturnPage = state.page;
    }
    state.page = page;
    render();
    window.scrollTo({ top: 0, behavior: 'instant' });
}

function render() {
    document.querySelector('#back').hidden = state.page === 'menu';
    document.querySelectorAll('.bottom-nav button').forEach(button => {
        button.classList.toggle('active', button.dataset.page === state.page);
    });

    switch (state.page) {
        case 'menu': renderMenu(); break;
        case 'product': renderProduct(); break;
        case 'cart': renderCart(); break;
        case 'checkout': renderCheckout(); break;
        case 'status': renderStatus(); break;
        case 'orders': renderOrders(); break;
        case 'profile': renderProfile(); break;
        case 'edit-profile': renderProfileEditor(); break;
    }
}

// Кнопки используют data-page, data-product и data-action из HTML-шаблонов.
function handleButtonClick(event) {
    const button = event.target.closest('button');
    if (!button || button.disabled) {
        return;
    }

    const data = button.dataset;
    if (data.page) {
        return navigate(data.page);
    }
    if (data.category) {
        state.category = data.category;
        return render();
    }
    if (data.product) {
        state.selected = Number(data.product);
        state.quantity = 1;
        return navigate('product');
    }
    if (data.variant) {
        state.selected = Number(data.variant);
        return render();
    }
    if (data.add) {
        return addToCart(Number(data.add));
    }
    if (data.order) {
        state.selected = Number(data.order);
        return navigate('status');
    }

    const productId = Number(data.id);
    switch (data.action) {
        case 'plus':
            changeCartQuantity(productId, 1);
            break;
        case 'minus':
            changeCartQuantity(productId, -1);
            break;
        case 'detail-plus':
            state.quantity = Math.min(99, state.quantity + 1);
            render();
            break;
        case 'detail-minus':
            state.quantity = Math.max(1, state.quantity - 1);
            render();
            break;
        case 'add-detail':
            addToCart(state.selected, state.quantity);
            break;
        case 'refresh':
            renderStatus();
            break;
    }
}

function handleSearchInput(event) {
    if (event.target.id !== 'search') {
        return;
    }

    const cursorPosition = event.target.selectionStart;
    state.query = event.target.value;
    renderMenu();

    // Перерисовка заменяет input; возвращаем фокус и положение курсора.
    const searchInput = document.querySelector('#search');
    searchInput.focus();
    try {
        searchInput.setSelectionRange(cursorPosition, cursorPosition);
    } catch {
        // Некоторые браузеры не поддерживают выделение для type="search".
    }
}

function handleImageError(event) {
    if (!(event.target instanceof HTMLImageElement)) {
        return;
    }

    const placeholder = document.createElement('div');
    placeholder.className = event.target.className + ' photo-empty';
    placeholder.textContent = 'Фото скоро появится';
    event.target.replaceWith(placeholder);
}

document.addEventListener('click', handleButtonClick);
view.addEventListener('input', handleSearchInput);
document.addEventListener('error', handleImageError, true);
view.addEventListener('submit', event => {
    if (event.target.id === 'edit-profile') {
        event.preventDefault();
        Object.assign(state.profile, Object.fromEntries(new FormData(event.target)));
        saveState();
        navigate(profileReturnPage);
        return;
    }
    if (event.target.id === 'checkout') {
        event.preventDefault();
        submitOrder(event.target);
    }
});
document.querySelector('#back').onclick = () => {
    if (state.page === 'edit-profile') return navigate(profileReturnPage);
    navigate(state.page === 'checkout' ? 'cart' : 'menu');
};
document.querySelector('#home').onclick = () => navigate('menu');

// Начальная загрузка каталога.
async function initialize() {
    try {
        const catalogUrl = DEMO ? '/frontend/demo-products.json' : '/products';
        const products = await api(catalogUrl);
        if (!Array.isArray(products)) {
            throw Error('Неверный формат каталога');
        }

        // Временно скрываем заказные пироги, включая сладкие из «Десертов».
        state.products = products.filter(product =>
            !product.categories.includes('Пироги на заказ') &&
            nameWithoutWeight(product.name) === product.name
        );
        render();
        window.WebApp?.ready?.();
    } catch (error) {
        view.innerHTML = `
            <div class="empty">
                <h1>Меню не загрузилось</h1>
                <p class="error">${escapeHtml(error.message)}</p>
                <button class="primary" onclick="location.reload()">Повторить</button>
            </div>
        `;
    }
}

restoreState();
initialize();
