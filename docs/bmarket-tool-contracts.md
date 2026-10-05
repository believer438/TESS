# B-Market tools exposed to TESS

## `get_product`

- Tool ID: `get_product`
- B-Market operation: `catalog.get_product`
- Permission: `commerce:read` in TESS, enforced as `product.read` by B-Market
- Risk: `LOW`
- Side effects: none
- Confirmation: not required
- Input: `{ "product_id": "..." }`
- Output: public product fields only (`id`, `name`, `slug`, `description`,
  `shop_id`, `brand_id`)
- Source of truth: B-Market Catalog
- Not found: `PRODUCT_NOT_FOUND`

TESS must call this tool after entity resolution or product search when it needs
to confirm one product. It must not infer publication, visibility, ownership,
price, stock or delivery from the returned summary. Those facts belong to the
Catalog, Pricing, Inventory and Shipping tools respectively.

## Customer / Seller 360

`customer.get_customer_360` et `seller.get_seller_360` sont des lectures
scopées à l'utilisateur authentifié. Leur entrée est `{}` : TESS ne transmet
pas d'identifiant arbitraire. B-Market résout l'identité depuis le token et
renvoie uniquement les agrégats sûrs documentés dans le backend.

Ils sont sans effet de bord, sans confirmation et ne retournent ni secret,
token, compte bancaire, document KYC ni données d'un autre utilisateur.

## `delivery.get_my_tasks`

- Tool ID: `delivery.get_my_tasks`
- B-Market operation: `GET /api/v1/delivery/drivers/me/tasks`
- Permission: `delivery:execute` dans TESS, enforced as `delivery.execute` par B-Market
- Risk: `LOW`
- Side effects: none
- Confirmation: not required
- Input: `{}`
- Output: les tâches assignées au chauffeur authentifié, avec état, adresses
  d'exécution et preuve publique éventuelle
- Source of truth: B-Market Delivery Fleet

TESS ne doit pas demander un `driver_id` ou un `user_id` arbitraire. B-Market
résout le chauffeur depuis le token et refuse l'accès si le profil n'est pas
autorisé. Pour modifier une étape de livraison ou enregistrer une preuve,
l'interface chauffeur utilise les routes d'exécution dédiées et l'état confirmé
par le backend ; la lecture de cette liste ne vaut pas confirmation de livraison.

## `payment.get_manual_options`

- Operation B-Market : `GET /api/v1/payments/manual/options?currency=CDF`
- Permission TESS : `payments:read`
- Effet de bord : aucun
- Entrée : `{ "currency": "CDF" }`
- Sortie : méthodes et instructions non secrètes uniquement

TESS utilise cet outil pour expliquer les méthodes configurées. Il ne déduit
jamais qu'une preuve est payée et ne transmet aucun secret de fournisseur.

## `payment.get_manual_submission`

- Operation B-Market : `GET /api/v1/payments/manual/{submission_id}`
- Permission TESS : `payments:read`
- Effet de bord : aucun
- Entrée : `{ "submission_id": "..." }`

B-Market vérifie que la demande appartient à l'utilisateur authentifié. TESS
ne peut ni approuver, ni rejeter, ni consommer un paiement par cette lecture.
