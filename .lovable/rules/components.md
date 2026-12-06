# Components

Component catalog for **Codebase Migration Studio**. Import all components from `@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd`.

### AcademyCatalog

```ts
import { AcademyCatalog } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

**Props:**

| Prop | Type | Default |
|---|---|---|
| `level` | string | `all` |

### AcademyClassroom

```ts
import { AcademyClassroom } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

**Props:**

| Prop | Type | Default |
|---|---|---|
| `id` | string | `—` |

### AcademyCourse

```ts
import { AcademyCourse } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

**Props:**

| Prop | Type | Default |
|---|---|---|
| `slug` | string | `—` |

### AcademyError

```ts
import { AcademyError } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### AcademyNotFound

```ts
import { AcademyNotFound } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### AcademyShell

```ts
import { AcademyShell } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### AcademyStudent

```ts
import { AcademyStudent } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### AcademyVerify

```ts
import { AcademyVerify } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

**Props:**

| Prop | Type | Default |
|---|---|---|
| `number` | string | `—` |

### AcademyWorkspace

```ts
import { AcademyWorkspace } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

**Props:**

| Prop | Type | Default |
|---|---|---|
| `admin` | boolean | `—` |

### AdminCryptoPayments

```ts
import { AdminCryptoPayments } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### AdminPriceDashboard

```ts
import { AdminPriceDashboard } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### Badge

```ts
import { Badge } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

**Props:**

| Prop | Type | Default |
|---|---|---|
| `variant` | default · secondary · destructive · outline | `default` |

### Button

```ts
import { Button } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

**Props:**

| Prop | Type | Default |
|---|---|---|
| `variant` | default · destructive · outline · secondary · ghost · link | `default` |
| `size` | default · sm · lg · icon | `default` |
| `asChild` | boolean | `false` |

### Card

```ts
import { Card } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### CardContent

```ts
import { CardContent } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### CardDescription

```ts
import { CardDescription } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### CardFooter

```ts
import { CardFooter } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### CardHeader

```ts
import { CardHeader } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### CardTitle

```ts
import { CardTitle } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### CartLink

```ts
import { CartLink } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### Checkbox

```ts
import { Checkbox } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### Constants

```ts
import { Constants } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### ContributionReceipt

```ts
import { ContributionReceipt } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

Display an owner's immutable membership contribution invoice. A paid receipt and zero balance require a confirmed production payment.

**Props:**

| Prop | Type | Default |
|---|---|---|
| `payment` | any | `—` |
| `fullName` | string | `—` |
| `membershipCode` | string | `—` |

**Examples:**

_Membership payment acknowledgement_
```tsx
<ContributionReceipt payment={payment} fullName={member.full_name} membershipCode={member.member_no} />
```

**Avoid:**

- Never label a sandbox or unverified payment as paid.
- Do not call this a tax invoice or invent an M-Pesa reference.

### CryptoPayment

```ts
import { CryptoPayment } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

**Props:**

| Prop | Type | Default |
|---|---|---|
| `amountKes` | number | `—` |
| `purpose` | any | `—` |
| `reference` | string | `—` |
| `className` | string | `—` |

### DarajaProductionCheck

```ts
import { DarajaProductionCheck } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### DarajaSandboxCheck

```ts
import { DarajaSandboxCheck } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### DigitalIdCard

```ts
import { DigitalIdCard } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

**Props:**

| Prop | Type | Default |
|---|---|---|
| `fullName` | string | `—` |
| `membershipCode` | string | `—` |
| `nationalId` | string | `—` |
| `county` | string | `—` |
| `position` | string | `—` |
| `photoUrl` | string | `—` |
| `memberSince` | string | `—` |
| `presidentName` | string | `David Muigai Miringu` |
| `presidentSignatureUrl` | string | `—` |
| `motto` | string | `—` |
| `objectives` | any | `—` |
| `className` | string | `—` |

### FarmCostCalculator

```ts
import { FarmCostCalculator } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### Input

```ts
import { Input } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### Label

```ts
import { Label } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### MembershipDocuments

```ts
import { MembershipDocuments } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

Provide private membership card PDF/PNG and contribution invoice downloads. Mount only with owner-authorized data and server-confirmed card eligibility.

**Props:**

| Prop | Type | Default |
|---|---|---|
| `payment` | any | `—` |
| `cardProps` | any | `—` |
| `cardUnlocked` | boolean | `—` |

**Examples:**

_Approved member's documents_
```tsx
<MembershipDocuments payment={payment} cardProps={cardDetails} cardUnlocked={digitalCardUnlocked} />
```

**Avoid:**

- Never mount active cards based on client-supplied payment status.
- Do not expose private documents through public file URLs.

### OrderReceipt

```ts
import { OrderReceipt } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### PortalShell

```ts
import { PortalShell } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### Progress

```ts
import { Progress } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### Select

```ts
import { Select } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### SelectContent

```ts
import { SelectContent } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### SelectGroup

```ts
import { SelectGroup } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### SelectItem

```ts
import { SelectItem } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### SelectLabel

```ts
import { SelectLabel } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### SelectScrollDownButton

```ts
import { SelectScrollDownButton } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### SelectScrollUpButton

```ts
import { SelectScrollUpButton } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### SelectSeparator

```ts
import { SelectSeparator } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### SelectTrigger

```ts
import { SelectTrigger } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### SelectValue

```ts
import { SelectValue } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### ShopCartProvider

```ts
import { ShopCartProvider } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### ShopDeliveryQuotes

```ts
import { ShopDeliveryQuotes } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

National administrators resolve legacy or international unpriced orders using verified packed weight and county or a confirmed courier quote. Newly created Kenyan orders with configured product weights receive automatic fees and need no manual approval.

**Examples:**

_Administrator delivery workspace_
```tsx
<ShopDeliveryQuotes aria-label="Delivery approvals" />
```

**Avoid:**

- Do not treat shopper-entered or estimated product weights as verified packed weight.
- Do not expose legacy delivery approval actions to customers or require manual approval for automatically priced Kenyan orders.

### ShopFulfilment

```ts
import { ShopFulfilment } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### Table

```ts
import { Table } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### TableBody

```ts
import { TableBody } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### TableCaption

```ts
import { TableCaption } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### TableCell

```ts
import { TableCell } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### TableFooter

```ts
import { TableFooter } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### TableHead

```ts
import { TableHead } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### TableHeader

```ts
import { TableHeader } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### TableRow

```ts
import { TableRow } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### Tabs

```ts
import { Tabs } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### TabsContent

```ts
import { TabsContent } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### TabsList

```ts
import { TabsList } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### TabsTrigger

```ts
import { TabsTrigger } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

### Textarea

```ts
import { Textarea } from "@ws-78a0e5377e1b2f44578c/bf2d016a-4949-4243-a5cc-c9149b8b72cd"
```

