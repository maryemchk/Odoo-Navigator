import sys
import os
import argparse
import getpass
import re
import json
import xmlrpc.client
from typing import Dict, Any, List, Tuple, Optional, Union

# ====== CONFIGURATION AND ARGUMENT PARSING ======
def parse_arguments():
    parser = argparse.ArgumentParser(description='Enhanced Odoo Command-Line Assistant')
    parser.add_argument('--host', default='localhost', help='Odoo host (default: localhost)')
    parser.add_argument('--port', type=int, default=8069, help='Odoo port (default: 8069)')
    parser.add_argument('--db', default='adminadmin', help='Odoo database name (default: adminadmin)')
    parser.add_argument('--user', default='chakrounmeryem23@gmail.com', help='Odoo username')
    parser.add_argument('--password', help='Odoo password (will prompt if not provided)')
    parser.add_argument('--command', help='Run a single command and exit')
    parser.add_argument('--setup', action='store_true', help='Run setup to configure URL mappings')
    
    return parser.parse_args()

# ====== ODOO CONNECTOR ======
class OdooConnector:
    def __init__(self, host: str, port: int, db: str, username: str, password: str):
        """Initialize connection to Odoo"""
        self.host = host
        self.port = port
        self.db = db
        self.username = username
        self.password = password
        
        # XML-RPC endpoints
        self.common_url = f'http://{host}:{port}/xmlrpc/2/common'
        self.object_url = f'http://{host}:{port}/xmlrpc/2/object'
        
        # Authenticate and get user ID
        self.common = xmlrpc.client.ServerProxy(self.common_url)
        self.uid = self.common.authenticate(db, username, password, {})
        
        if not self.uid:
            raise Exception("❌ Authentication failed. Check your DB, username, and password.")
        
        # Create object endpoint proxy
        self.models = xmlrpc.client.ServerProxy(self.object_url)
    
    def search_read(self, model: str, domain: List[Tuple], fields: List[str] = None, 
                   limit: int = None, offset: int = 0, order: str = None) -> List[Dict[str, Any]]:
        """Search and read records from a model"""
        if fields is None:
            fields = ['name', 'id']  # Default fields
        
        kwargs = {
            'fields': fields,
            'offset': offset
        }
        
        if limit:
            kwargs['limit'] = limit
            
        if order:
            kwargs['order'] = order
        
        return self.models.execute_kw(
            self.db, self.uid, self.password,
            model, 'search_read',
            [domain], kwargs
        )
    
    def get_fields(self, model: str) -> Dict[str, Dict[str, Any]]:
        """Get field definitions for a model"""
        return self.models.execute_kw(
            self.db, self.uid, self.password,
            model, 'fields_get',
            [], {'attributes': ['string', 'help', 'type']}
        )
    
    def get_action_by_model(self, model: str) -> Optional[Dict[str, Any]]:
        """Get action for a model"""
        actions = self.search_read(
            'ir.actions.act_window',
            [('res_model', '=', model)],
            ['id', 'name', 'view_mode'],
            limit=1
        )
        
        if actions:
            return actions[0]
        return None
    
    def get_menu_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        """Get menu by name"""
        menus = self.search_read(
            'ir.ui.menu',
            [('name', 'ilike', name)],
            ['id', 'name', 'action'],
            limit=1
        )
        
        if menus:
            return menus[0]
        return None
    
    def get_action_by_id(self, action_id: int) -> Optional[Dict[str, Any]]:
        """Get action by ID"""
        actions = self.search_read(
            'ir.actions.act_window',
            [('id', '=', action_id)],
            ['id', 'name', 'res_model', 'view_mode'],
            limit=1
        )
        
        if actions:
            return actions[0]
        return None
    
    def get_base_url(self) -> str:
        """Get the base URL for web links"""
        return f"http://{self.host}:{self.port}"
    
    def get_all_menus(self) -> List[Dict[str, Any]]:
        """Get all menus"""
        return self.search_read(
            'ir.ui.menu',
            [('parent_id', '=', False)],  # Top-level menus
            ['id', 'name', 'action'],
            limit=20
        )
    
    def get_child_menus(self, parent_id: int) -> List[Dict[str, Any]]:
        """Get child menus for a parent menu"""
        return self.search_read(
            'ir.ui.menu',
            [('parent_id', '=', parent_id)],
            ['id', 'name', 'action'],
            limit=20
        )

# ====== INTENT PARSER ======
class IntentParser:
    def __init__(self):
        # Define patterns for different types of commands
        self.navigation_patterns = [
            r"(?:go to|open|navigate to|show|get to|take me to|bring up) (?:the )?(.*?) (?:page|module|menu|screen)",
            r"(?:go to|open|navigate to|show|get to|take me to|bring up) (?:the )?(.*?)(?:$| page| module| screen)",
            r"(?:get|take) me to (.*?)(?:$| page| module| screen)",
        ]
        
        self.data_retrieval_patterns = [
            r"(?:show|list|get|display|find) (?:all |the )?(.*?)(?:$| list| records)",
            r"(?:what|which) (.*?) (?:do we have|are available|exist)"
        ]
        
        self.filter_patterns = [
            r"(?:where|with|having) (.*?)(?:$|\.)",
            r"(?:in|from|at) (.*?)(?:$|\.)",
            r"(?:that are|which are) (.*?)(?:$|\.)"
        ]
        
        self.limit_patterns = [
            r"(?:limit|only|just) (\d+)",
            r"(\d+) (?:records|results)"
        ]
        
        # Map common terms to Odoo modules
        self.module_mapping = {
            "sales": "sale.order",
            "sale orders": "sale.order",
            "sale order": "sale.order",
            "orders": "sale.order",
            "invoices": "account.move",
            "invoice": "account.move",
            "bills": "account.move",
            "customers": "res.partner",
            "customer": "res.partner",
            "partners": "res.partner",
            "partner": "res.partner",
            "products": "product.template",
            "product": "product.template",
            "inventory": "stock.quant",
            "stock": "stock.quant",
            "purchases": "purchase.order",
            "purchase orders": "purchase.order",
            "purchase": "purchase.order",
            "employees": "hr.employee",
            "employee": "hr.employee",
            "users": "res.users",
            "user": "res.users",
            "payments": "account.payment",
            "payment": "account.payment",
            "leads": "crm.lead",
            "lead": "crm.lead",
            "opportunities": "crm.lead",
            "opportunity": "crm.lead",
            "settings": "res.config.settings",
            "configuration": "res.config.settings",
            "apps": "ir.module.module",
            "modules": "ir.module.module",
            "dashboard": "board.board",
            "inbox": "mail.message",
            "discuss": "mail.message",
            "messages": "mail.message",
        }
        
        # Map common filter terms
        self.filter_mapping = {
            "open": ("state", "=", "draft"),
            "draft": ("state", "=", "draft"),
            "confirmed": ("state", "=", "confirmed"),
            "done": ("state", "=", "done"),
            "paid": ("payment_state", "=", "paid"),
            "unpaid": ("payment_state", "=", "not_paid"),
            "today": ("date", "=", "today"),
            "this week": ("date", ">=", "this_week"),
            "this month": ("date", ">=", "this_month"),
            "high priority": ("priority", "=", "high"),
        }
        
        # Map navigation targets to menu names
        self.navigation_mapping = {
            "sales": "Sales",
            "invoices": "Invoicing",
            "customers": "Contacts",
            "products": "Products",
            "inventory": "Inventory",
            "purchases": "Purchase",
            "employees": "Employees",
            "settings": "Settings",
            "apps": "Apps",
            "modules": "Apps",
            "dashboard": "Dashboard",
            "calendar": "Calendar",
            "discuss": "Discuss",
            "inbox": "Inbox",
            "messages": "Inbox",
            "crm": "CRM",
            "leads": "Leads",
            "opportunities": "Opportunities",
            "website": "Website",
            "pos": "Point of Sale",
            "manufacturing": "Manufacturing",
            "projects": "Projects",
        }
        
        # Single word commands that should be treated as navigation
        self.navigation_keywords = [
            "sales", "invoices", "customers", "products", "inventory", 
            "purchases", "employees", "settings", "apps", "modules", 
            "dashboard", "calendar", "discuss", "inbox", "messages", "crm", "leads", 
            "opportunities", "website", "pos", "manufacturing", "projects"
        ]
    
    def parse(self, user_input: str) -> Dict[str, Any]:
        """Parse user input and return structured intent data"""
        user_input = user_input.lower().strip()
        
        # Handle empty input
        if not user_input:
            return {
                "type": "unknown",
                "entity": "",
                "entity_model": None,
                "navigation_target": None,
                "filters": [],
                "limit": None,
                "original_input": user_input
            }
        
        # Handle single word commands that should be navigation
        if user_input in self.navigation_keywords:
            return {
                "type": "navigation",
                "entity": user_input,
                "entity_model": self._map_to_odoo_model(user_input),
                "navigation_target": self._map_to_navigation_target(user_input),
                "filters": [],
                "limit": None,
                "original_input": user_input
            }
        
        # Determine the primary intent
        intent_type = self._determine_intent_type(user_input)
        
        # Extract the main entity and any filters
        entity, filters = self._extract_entity_and_filters(user_input, intent_type)
        
        # Extract any limit on the number of records
        limit = self._extract_limit(user_input)
        
        # Map entity to model and navigation target
        entity_model = self._map_to_odoo_model(entity)
        navigation_target = self._map_to_navigation_target(entity)
        
        return {
            "type": intent_type,
            "entity": entity,
            "entity_model": entity_model,
            "navigation_target": navigation_target,
            "filters": filters,
            "limit": limit,
            "original_input": user_input
        }
    
    def _determine_intent_type(self, user_input: str) -> str:
        """Determine if this is a navigation or data retrieval intent"""
        for pattern in self.navigation_patterns:
            if re.search(pattern, user_input):
                return "navigation"
        
        # Check for phrases that strongly indicate navigation
        navigation_phrases = ["take me to", "get me to", "go to", "navigate to", "open"]
        for phrase in navigation_phrases:
            if phrase in user_input:
                return "navigation"
        
        return "data_retrieval"  # Default to data retrieval
    
    def _extract_entity_and_filters(self, user_input: str, intent_type: str) -> Tuple[str, List[Tuple]]:
        """Extract the main entity and any filters from the user input"""
        entity = ""
        filters = []
        
        # Extract entity based on intent type
        if intent_type == "navigation":
            # Try all navigation patterns
            for pattern in self.navigation_patterns:
                match = re.search(pattern, user_input)
                if match:
                    entity = match.group(1).strip()
                    break
            
            # If no match, try to extract entity after navigation phrases
            if not entity:
                navigation_phrases = ["take me to", "get me to", "go to", "navigate to", "open"]
                for phrase in navigation_phrases:
                    if phrase in user_input:
                        # Extract everything after the phrase
                        entity = user_input.split(phrase, 1)[1].strip()
                        break
        else:  # data_retrieval
            for pattern in self.data_retrieval_patterns:
                match = re.search(pattern, user_input)
                if match:
                    entity = match.group(1).strip()
                    break
        
        # Extract filters
        for pattern in self.filter_patterns:
            match = re.search(pattern, user_input)
            if match:
                filter_text = match.group(1).strip()
                parsed_filters = self._parse_filter_text(filter_text)
                filters.extend(parsed_filters)
        
        # If no entity was found, try to infer from the first word
        if not entity and " " in user_input:
            potential_entity = user_input.split(" ")[1]  # Skip the first word (verb)
            if potential_entity in self.module_mapping:
                entity = potential_entity
        
        # If still no entity, check if the input directly matches a module
        if not entity:
            for key in self.module_mapping:
                if key in user_input:
                    entity = key
                    break
        
        # If still no entity but this is navigation, use the whole input
        if not entity and intent_type == "navigation":
            entity = user_input
        
        return entity, filters
    
    def _parse_filter_text(self, filter_text: str) -> List[Tuple]:
        """Parse filter text into Odoo domain filters"""
        filters = []
        
        # Check for predefined filters
        for key, filter_tuple in self.filter_mapping.items():
            if key in filter_text:
                filters.append(filter_tuple)
        
        # Handle common filter patterns
        # This is a simplified implementation - in a real system, you'd use more sophisticated NLP
        
        # Check for equality filters (X is Y, X = Y)
        equality_match = re.search(r"(\w+) (?:is|=) (\w+)", filter_text)
        if equality_match:
            field, value = equality_match.groups()
            filters.append((field, "=", value))
        
        # Check for greater than filters (X > Y, X greater than Y)
        gt_match = re.search(r"(\w+) (?:>|greater than) (\w+)", filter_text)
        if gt_match:
            field, value = gt_match.groups()
            filters.append((field, ">", value))
        
        # Check for less than filters (X < Y, X less than Y)
        lt_match = re.search(r"(\w+) (?:<|less than) (\w+)", filter_text)
        if lt_match:
            field, value = lt_match.groups()
            filters.append((field, "<", value))
        
        return filters
    
    def _extract_limit(self, user_input: str) -> Optional[int]:
        """Extract a limit on the number of records to return"""
        for pattern in self.limit_patterns:
            match = re.search(pattern, user_input)
            if match:
                try:
                    return int(match.group(1))
                except ValueError:
                    pass
        return None
    
    def _map_to_odoo_model(self, entity: str) -> Optional[str]:
        """Map a common term to an Odoo model"""
        return self.module_mapping.get(entity)
    
    def _map_to_navigation_target(self, entity: str) -> Optional[str]:
        """Map a common term to a navigation target"""
        return self.navigation_mapping.get(entity)

# ====== DATA RETRIEVER ======
class DataRetriever:
    def __init__(self, odoo_connector: OdooConnector):
        """Initialize with an OdooConnector instance"""
        self.odoo = odoo_connector
        self.field_cache = {}
        
        # Define default fields for common models
        self.default_fields = {
            'sale.order': ['name', 'partner_id', 'amount_total', 'state', 'date_order'],
            'account.move': ['name', 'partner_id', 'amount_total', 'state', 'payment_state', 'invoice_date'],
            'res.partner': ['name', 'email', 'phone', 'city', 'country_id'],
            'product.template': ['name', 'list_price', 'default_code', 'type', 'categ_id'],
            'stock.quant': ['product_id', 'location_id', 'quantity', 'reserved_quantity'],
            'purchase.order': ['name', 'partner_id', 'amount_total', 'state', 'date_order'],
            'hr.employee': ['name', 'work_email', 'department_id', 'job_id'],
            'crm.lead': ['name', 'partner_id', 'expected_revenue', 'stage_id', 'priority'],
        }
    
    def retrieve_data(self, intent: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Retrieve data based on the intent"""
        model = intent['entity_model']
        if not model:
            raise ValueError(f"❌ Unknown entity type: {intent['entity']}")
        
        # Get the fields to retrieve
        fields = self._get_fields_for_model(model)
        
        # Build domain filters
        domain = self._build_domain(intent['filters'])
        
        # Get limit
        limit = intent.get('limit', 5)  # Default to 5 records
        
        # Retrieve the data
        return self.odoo.search_read(model, domain, fields, limit=limit)
    
    def _get_fields_for_model(self, model: str) -> List[str]:
        """Get the relevant fields for a model"""
        if model in self.field_cache:
            return self.field_cache[model]
        
        # Use default fields if available
        if model in self.default_fields:
            fields = self.default_fields[model]
        else:
            # Get all fields for the model
            all_fields = self.odoo.get_fields(model)
            
            # Select common fields that are useful to display
            common_fields = ['id', 'name', 'state', 'date', 'create_date', 'amount_total', 
                            'partner_id', 'user_id', 'company_id', 'currency_id']
            
            # Filter to fields that exist in this model
            fields = ['id']  # Always include ID
            for field in common_fields:
                if field in all_fields:
                    fields.append(field)
        
        # Cache for future use
        self.field_cache[model] = fields
        return fields
    
    def _build_domain(self, filters: List[Tuple]) -> List:
        """Build an Odoo domain from filters"""
        if not filters:
            return []
        
        domain = []
        for field, operator, value in filters:
            # Handle special values
            if value == 'today':
                domain.append((field, operator, 'today'))
            elif value == 'this_week':
                domain.append((field, '>=', 'this_week'))
                domain.append((field, '<=', 'this_week'))
            elif value == 'this_month':
                domain.append((field, '>=', 'this_month'))
                domain.append((field, '<=', 'this_month'))
            else:
                domain.append((field, operator, value))
        
        return domain

# ====== URL BUILDER ======
class UrlBuilder:
    def __init__(self, odoo_connector: OdooConnector):
        """Initialize with an OdooConnector instance"""
        self.odoo = odoo_connector
        self.action_cache = {}
        self.menu_cache = {}
        
        # Load custom mappings if available
        self.custom_mappings = self._load_custom_mappings()
        
        # Default mappings as fallback
        self.default_mappings = {
            "sales": {"action": 313, "model": "sale.order", "view_type": "kanban", "menu_id": 181},
            "settings": {"action": 10, "menu_id": 4},
            "apps": {"action": 113, "menu_id": 95},
            "inbox": {"action": 123, "menu_id": 81},
            "discuss": {"action": 123, "menu_id": 81},
            "messages": {"action": 123, "menu_id": 81},
        }
    
    def _load_custom_mappings(self) -> Dict[str, Dict[str, Any]]:
        """Load custom mappings from file"""
        config_file = os.path.expanduser("~/.odoo_assistant_mappings.json")
        if os.path.exists(config_file):
            try:
                with open(config_file, 'r') as f:
                    return json.load(f)
            except Exception as e:
                print(f"⚠️ Warning: Could not load custom mappings: {str(e)}")
        
        return {}
    
    def save_custom_mappings(self):
        """Save custom mappings to file"""
        config_file = os.path.expanduser("~/.odoo_assistant_mappings.json")
        try:
            with open(config_file, 'w') as f:
                json.dump(self.custom_mappings, f, indent=2)
            print(f"✅ Custom mappings saved to {config_file}")
        except Exception as e:
            print(f"❌ Error saving custom mappings: {str(e)}")
    
    def add_custom_mapping(self, entity: str, action_id: int, model: str = None, 
                          view_type: str = None, menu_id: int = None):
        """Add a custom mapping"""
        mapping = {}
        if action_id:
            mapping["action"] = action_id
        if model:
            mapping["model"] = model
        if view_type:
            mapping["view_type"] = view_type
        if menu_id:
            mapping["menu_id"] = menu_id
        
        self.custom_mappings[entity] = mapping
    
    def build_url_for_intent(self, intent: Dict[str, Any]) -> str:
        """Build a URL for the given intent"""
        entity = intent['entity']
        navigation_target = intent['navigation_target']
        
        # Check if we have a custom mapping for this entity
        if entity in self.custom_mappings:
            return self._build_url_from_mapping(self.custom_mappings[entity])
        
        # Check if we have a default mapping for this entity
        if entity in self.default_mappings:
            return self._build_url_from_mapping(self.default_mappings[entity])
        
        # Try to find menu and action for this entity
        menu_info = None
        action_info = None
        
        # Try to find by navigation target
        if navigation_target:
            menu_info = self._get_menu_info(navigation_target)
            if menu_info and menu_info.get('action'):
                action_info = self._get_action_info(menu_info['action'])
        
        # If no action found yet, try by model
        model = intent['entity_model']
        if model and not action_info:
            action_info = self._get_action_info_by_model(model)
        
        # Build URL based on what we found
        if action_info and menu_info:
            # We have both action and menu
            return self._build_full_url(
                action_id=action_info['id'],
                model=action_info.get('res_model', model),
                view_type=action_info.get('view_mode', 'list').split(',')[0],
                menu_id=menu_info['id']
            )
        elif action_info:
            # We have action but no menu
            return self._build_full_url(
                action_id=action_info['id'],
                model=action_info.get('res_model', model),
                view_type=action_info.get('view_mode', 'list').split(',')[0]
            )
        elif menu_info:
            # We have menu but no action
            return self._build_full_url(menu_id=menu_info['id'])
        
        # Special case for settings
        if entity == "settings" or "settings" in entity:
            return self._build_full_url(menu_id=4)
        
        # Special case for apps/modules
        if entity == "apps" or entity == "modules" or "apps" in entity or "modules" in entity:
            return self._build_full_url(action_id=113, menu_id=95)
        
        # Fallback to search
        return f"{self.odoo.get_base_url()}/web#action=search&query={entity}"
    
    def _get_menu_info(self, name: str) -> Optional[Dict[str, Any]]:
        """Get menu info by name"""
        if name in self.menu_cache:
            return self.menu_cache[name]
        
        menu_info = self.odoo.get_menu_by_name(name)
        if menu_info:
            self.menu_cache[name] = menu_info
            return menu_info
        
        return None
    
    def _get_action_info(self, action_id: int) -> Optional[Dict[str, Any]]:
        """Get action info by ID"""
        if action_id in self.action_cache:
            return self.action_cache[action_id]
        
        action_info = self.odoo.get_action_by_id(action_id)
        if action_info:
            self.action_cache[action_id] = action_info
            return action_info
        
        return None
    
    def _get_action_info_by_model(self, model: str) -> Optional[Dict[str, Any]]:
        """Get action info by model"""
        if model in self.action_cache:
            return self.action_cache[model]
        
        action_info = self.odoo.get_action_by_model(model)
        if action_info:
            self.action_cache[model] = action_info
            return action_info
        
        return None
    
    def _build_url_from_mapping(self, mapping: Dict[str, Any]) -> str:
        """Build URL from a mapping"""
        params = []
        
        if 'action' in mapping:
            params.append(f"action={mapping['action']}")
        
        if 'model' in mapping:
            params.append(f"model={mapping['model']}")
        
        if 'view_type' in mapping:
            params.append(f"view_type={mapping['view_type']}")
        
        if 'menu_id' in mapping:
            params.append(f"menu_id={mapping['menu_id']}")
        
        return f"{self.odoo.get_base_url()}/web#{('&').join(params)}"
    
    def _build_full_url(self, action_id: int = None, model: str = None, 
                       view_type: str = None, menu_id: int = None) -> str:
        """Build a full URL with all parameters"""
        params = []
        
        if action_id:
            params.append(f"action={action_id}")
        
        if model:
            params.append(f"model={model}")
        
        if view_type:
            params.append(f"view_type={view_type}")
        
        if menu_id:
            params.append(f"menu_id={menu_id}")
        
        return f"{self.odoo.get_base_url()}/web#{('&').join(params)}"

# ====== RESULT FORMATTER ======
class ResultFormatter:
    @staticmethod
    def format_record(record: Dict[str, Any]) -> str:
        """Format a record for display"""
        if 'name' not in record:
            return str(record)
        
        parts = [record['name']]
        
        # Add partner name if available
        if 'partner_id' in record and record['partner_id']:
            if isinstance(record['partner_id'], list):
                parts.append(f"Client: {record['partner_id'][1]}")
            else:
                parts.append(f"Client: {record['partner_id']}")
        
        # Add amount if available
        if 'amount_total' in record:
            parts.append(f"Total: {record['amount_total']}")
        elif 'list_price' in record:
            parts.append(f"Price: {record['list_price']}")
        
        # Add state if available
        if 'state' in record:
            parts.append(f"State: {record['state']}")
        elif 'payment_state' in record:
            parts.append(f"Payment: {record['payment_state']}")
        
        # Add date if available
        if 'date_order' in record:
            parts.append(f"Date: {record['date_order']}")
        elif 'invoice_date' in record:
            parts.append(f"Date: {record['invoice_date']}")
        
        return " | ".join(parts)
    
    @staticmethod
    def format_records(records: List[Dict[str, Any]], entity: str) -> str:
        """Format a list of records for display"""
        if not records:
            return f"❌ No {entity} found matching your criteria"
        
        result = [f"✅ Found {len(records)} {entity}:"]
        
        for i, record in enumerate(records[:10], 1):
            result.append(f"{i}. {ResultFormatter.format_record(record)}")
        
        if len(records) > 10:
            result.append(f"...and {len(records) - 10} more records")
        
        return "\n".join(result)

# ====== SETUP WIZARD ======
class SetupWizard:
    def __init__(self, odoo_connector: OdooConnector, url_builder: UrlBuilder):
        """Initialize with an OdooConnector instance"""
        self.odoo = odoo_connector
        self.url_builder = url_builder
    
    def run_setup(self):
        """Run the setup wizard"""
        print("\n🔧 Odoo Assistant Setup Wizard")
        print("This wizard will help you configure custom URL mappings for your Odoo instance.")
        print("For each common page, you'll be asked to provide the action ID, model, view type, and menu ID.")
        print("You can find these values by navigating to the page in your browser and looking at the URL.")
        print("Example: http://localhost:8069/web#action=313&model=sale.order&view_type=kanban&menu_id=181")
        print("\nPress Enter to use the default value or leave blank to skip.")
        
        # Common pages to configure
        pages = ["sales", "inbox", "settings", "apps", "invoices", "customers", "products"]
        
        for page in pages:
            print(f"\n📄 Configuring {page.upper()} page:")
            
            # Get current mapping if exists
            current = self.url_builder.custom_mappings.get(page, {})
            default = self.url_builder.default_mappings.get(page, {})
            
            # Get values from user
            action_id = self._get_int_input(
                f"Action ID [{current.get('action', default.get('action', 'unknown'))}]: ", 
                current.get('action', default.get('action'))
            )
            
            model = self._get_str_input(
                f"Model [{current.get('model', default.get('model', 'unknown'))}]: ", 
                current.get('model', default.get('model'))
            )
            
            view_type = self._get_str_input(
                f"View Type [{current.get('view_type', default.get('view_type', 'list'))}]: ", 
                current.get('view_type', default.get('view_type', 'list'))
            )
            
            menu_id = self._get_int_input(
                f"Menu ID [{current.get('menu_id', default.get('menu_id', 'unknown'))}]: ", 
                current.get('menu_id', default.get('menu_id'))
            )
            
            # Add mapping if at least one value was provided
            if action_id or model or view_type or menu_id:
                self.url_builder.add_custom_mapping(page, action_id, model, view_type, menu_id)
                print(f"✅ Mapping added for {page}")
        
        # Save mappings
        self.url_builder.save_custom_mappings()
        
        print("\n✅ Setup complete! Your custom mappings have been saved.")
        print("You can run this setup again at any time with the --setup flag.")
    
    def _get_int_input(self, prompt: str, default: Any = None) -> Optional[int]:
        """Get integer input from user"""
        try:
            value = input(prompt)
            if not value:
                return default
            return int(value)
        except ValueError:
            print("❌ Invalid input. Please enter a number.")
            return self._get_int_input(prompt, default)
    
    def _get_str_input(self, prompt: str, default: Any = None) -> Optional[str]:
        """Get string input from user"""
        value = input(prompt)
        if not value:
            return default
        return value

# ====== MAIN APPLICATION ======
def main():
    args = parse_arguments()
    
    # Get password if not provided
    password = args.password
    if not password:
        password = getpass.getpass('Odoo Password: ')
    
    try:
        # Initialize components
        odoo = OdooConnector(args.host, args.port, args.db, args.user, password)
        intent_parser = IntentParser()
        data_retriever = DataRetriever(odoo)
        url_builder = UrlBuilder(odoo)
        
        print(f"✅ Connected to Odoo at {args.host}:{args.port}")
        
        # Run setup if requested
        if args.setup:
            setup_wizard = SetupWizard(odoo, url_builder)
            setup_wizard.run_setup()
            return
        
        # Run a single command if provided
        if args.command:
            process_command(args.command, intent_parser, odoo, data_retriever, url_builder)
            return
        
        # Interactive mode
        print("\n💬 Odoo Assistant ready. Type 'exit' or 'quit' to exit.")
        print("💡 Tip: Run with --setup to configure custom URL mappings for your Odoo instance.")
        
        while True:
            try:
                user_input = input("\nYou: ")
                if user_input.lower() in ('exit', 'quit'):
                    print("👋 Goodbye!")
                    break
                
                process_command(user_input, intent_parser, odoo, data_retriever, url_builder)
                
            except KeyboardInterrupt:
                print("\n👋 Exiting...")
                break
            except Exception as e:
                print(f"❌ Error: {str(e)}")
    
    except Exception as e:
        print(f"❌ Failed to connect to Odoo: {str(e)}")
        sys.exit(1)

def process_command(command: str, intent_parser: IntentParser, odoo: OdooConnector, 
                   data_retriever: DataRetriever, url_builder: UrlBuilder) -> None:
    """Process a user command and display the result"""
    if not command.strip():
        return
    
    # Parse the user's intent
    intent = intent_parser.parse(command)
    
    # Handle based on intent type
    if intent['type'] == 'navigation':
        url = url_builder.build_url_for_intent(intent)
        print(f"\n🔗 Navigation URL: {url}")
        print(f"📝 Description: Go to {intent['entity']} page in Odoo")
    
    elif intent['type'] == 'data_retrieval':
        try:
            if not intent['entity_model']:
                print(f"❌ I don't understand what you want to retrieve. Try a more specific command.")
                return
                
            records = data_retriever.retrieve_data(intent)
            print(f"\n{ResultFormatter.format_records(records, intent['entity'])}")
        except Exception as e:
            print(f"❌ Error retrieving data: {str(e)}")
    
    else:
        print("🤖 Sorry, I didn't understand your request. Try a more specific command.")

if __name__ == "__main__":
    main()