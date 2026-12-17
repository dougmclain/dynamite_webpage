"""
State-by-state HOA tax filing facts behind the /hoa-taxes/<state>/ pages.

One entry per state and DC: what a typical homeowners or condo association that
files federal Form 1120-H has to file with the state. Researched Dec 2026 from each
state revenue department's own pages and 2025 instructions; the full research table
with every source is in the project files (state-hoa-tax/).

Copy here is for boards and owners, so it describes what gets filed in plain words
and does not cite statutes.

Groups:
    every_year  a state return is filed every year
    if_taxable  a state return only when the 1120-H shows taxable income
    other       no income tax return, but another state filing can apply
    none        nothing to file with the state for the 1120-H
    check       the state hasn't said; we look at the association before filing
"""

from django.utils.text import slugify

GROUPS = {
    "every_year": "A state return every year",
    "if_taxable": "A state return only when there is taxable income",
    "other": "Another kind of state filing",
    "none": "No state return",
    "check": "Depends on the association",
}

FEDERAL_PRICE = 175
STATE_PRICE = 100
REVIEWED = "December 2026"


def _state(code, name, group, answer, summary, forms, due, sources, extra="", confirm=False):
    return {
        "code": code,
        "name": name,
        "slug": slugify(name),
        "group": group,
        "group_label": GROUPS[group],
        "answer": answer,
        "summary": summary,
        "forms": forms,
        "due": due,
        "sources": sources,
        "extra": extra,
        "confirm": confirm,
    }


STATE_TAXES = [
    _state(
        "AL", "Alabama", "every_year",
        "Yes. Alabama Form 20C every year.",
        "Alabama has no separate exemption for homeowners or condo associations, so an incorporated "
        "association files Alabama Form 20C every year with a copy of its federal 1120-H. Tax is owed "
        "only on the same income that is taxable on the 1120-H, usually interest, and Alabama has no "
        "minimum tax. Associations don't owe Alabama's business privilege tax.",
        [("Form 20C", "Alabama corporation income tax return, with a copy of the 1120-H")],
        "May 15 for a calendar-year association, one month after the federal return.",
        [("Alabama DOR: exempt organization filing", "https://revenue.alabama.gov/faqs/what-are-the-filing-requirements-for-an-exempt-organization-operating-in-alabama"),
         ("Alabama Form 20C instructions", "https://revenue.alabama.gov/wp-content/uploads/2025/01/24f20cinstr.pdf")],
    ),
    _state(
        "AK", "Alaska", "every_year",
        "Yes. Alaska Form 6000 every year.",
        "Alaska follows the federal treatment, so an association that files the federal 1120-H also "
        "files Alaska Form 6000 each year with a copy of the federal return. Tax is figured on the same "
        "taxable income as the 1120-H, and a typical association owes little or nothing.",
        [("Form 6000", "Alaska corporation net income tax return, with a copy of the 1120-H")],
        "May 15 for a calendar-year association, 30 days after the federal return.",
        [("Alaska Tax Division: corporate forms", "https://tax.alaska.gov/programs/programs/forms/index.aspx?60000")],
    ),
    _state(
        "AZ", "Arizona", "every_year",
        "Yes. Arizona Form 120A or 120 every year, with a $50 minimum.",
        "Arizona says plainly that associations filing Form 1120-H are not exempt from Arizona income "
        "tax. Every association files an Arizona corporate return, usually Form 120A, and pays at least "
        "the $50 minimum tax even when the 1120-H shows no taxable income. Arizona expects the return "
        "to be filed electronically.",
        [("Form 120A", "Arizona corporate income tax return (Form 120 for some associations)")],
        "April 15 for a calendar-year association.",
        [("Arizona Form 120A instructions (2025)", "https://azdor.gov/sites/default/files/document/FORMS_CORPORATE_2025_120A_i.pdf")],
    ),
    _state(
        "AR", "Arkansas", "check",
        "It depends. Arkansas has no written rule for associations.",
        "Arkansas hasn't published a rule for homeowners or condo associations. Depending on how the "
        "association is set up, it either files the Arkansas corporate return, Form AR1100CT, or applies "
        "to the state for exempt status, and even an exempt association reports interest income. We "
        "look at your association before filing and tell you which applies.",
        [("Form AR1100CT", "Arkansas corporation income tax return, when one is owed"),
         ("Form AR1023CT", "Application for exempt status, if the association qualifies")],
        "April 15 for a calendar-year association filing Form AR1100CT.",
        [("Arkansas corporation income tax instructions (2025)", "https://www.dfa.arkansas.gov/wp-content/uploads/CorporationIncomeTaxInstructions_2025.pdf")],
    ),
    _state(
        "CA", "California", "every_year",
        "Yes. Form 199 or 199N every year, and Form 100 when interest passes $100.",
        "California doesn't follow the federal 1120-H election on its own. An association with "
        "California exempt status files a short information return every year, Form 199, or the online "
        "199N postcard if its receipts are $50,000 or less. It also files Form 100 once its interest and "
        "other non-member income passes $100. An association that never got California exempt status "
        "files Form 100 every year and, if incorporated, pays at least the $800 minimum franchise tax.",
        [("Form 199 or FTB 199N", "Annual information return for an exempt association"),
         ("Form 100", "California corporation return, when non-member income passes $100, or every year without exempt status"),
         ("Form 3500", "One-time application for California exempt status")],
        "Form 100 by April 15 and Form 199 or 199N by May 15 for a calendar-year association.",
        [("FTB Publication 1028: guidelines for homeowners associations", "https://www.ftb.ca.gov/forms/misc/1028.html"),
         ("FTB 2025 Form 100 booklet", "https://www.ftb.ca.gov/forms/2025/2025-100-booklet.html")],
        extra="Plenty of California associations have never applied for exempt status and don't know "
              "it. We check before filing. For a year that goes on federal Form 1120, the California "
              "Form 100 is $200, and reinstating a lost California exemption is $350.",
    ),
    _state(
        "CO", "Colorado", "if_taxable",
        "Only when the 1120-H shows taxable income.",
        "Colorado follows the federal treatment of homeowners associations, so Colorado tax applies "
        "only to the same income that is taxable on the 1120-H, usually interest. When there is such "
        "income, the association files Colorado Form DR 0112. Colorado doesn't want a copy of the "
        "federal return sent in.",
        [("Form DR 0112", "Colorado C corporation income tax return, when the 1120-H shows taxable income")],
        "May 15 for a calendar-year association.",
        [("Colorado DR 0112 (2025)", "https://tax.colorado.gov/sites/tax/files/documents/DR0112_2025.pdf"),
         ("Colorado corporate income tax guide", "https://tax.colorado.gov/corporate-income-tax-guide")],
    ),
    _state(
        "CT", "Connecticut", "every_year",
        "Yes. Form CT-1120 every year, usually with no tax.",
        "Connecticut exempts associations that file the federal 1120-H, but the association still files "
        "Form CT-1120 each year to claim that exemption. No tax is due, the return has to be filed "
        "electronically, and the 1120-H is kept on hand rather than sent in.",
        [("Form CT-1120", "Connecticut corporation business tax return, filed to claim the exemption")],
        "May 15 for a calendar-year association.",
        [("Connecticut DRS: corporation business tax", "https://portal.ct.gov/DRS/Corporation-Tax/Tax-Information")],
    ),
    _state(
        "DE", "Delaware", "none",
        "No. Delaware exempts associations that file the 1120-H.",
        "Delaware exempts homeowners associations that meet the federal definition, so there is no "
        "Delaware income tax return. A nonprofit association generally doesn't need a Delaware business "
        "license or pay gross receipts tax either. An association incorporated in Delaware still files "
        "its annual report with the Division of Corporations, which isn't a tax return.",
        [],
        "",
        [("Delaware Division of Revenue: nonprofit corporations", "https://revenue.delaware.gov/business-tax-forms/non-profit-corporations/")],
    ),
    _state(
        "DC", "District of Columbia", "every_year",
        "Usually. Form D-20 every year, often at the $250 minimum.",
        "The District doesn't follow the federal 1120-H election, and associations aren't on its list of "
        "exempt organizations. An incorporated association doing business in DC generally files the D-20 "
        "franchise tax return every year and pays at least the $250 minimum. We confirm the "
        "association's status before filing.",
        [("Form D-20", "DC corporation franchise tax return"),
         ("Form FR-164", "Application for exemption, for an association that may qualify")],
        "April 15 for a calendar-year association.",
        [("DC OTR: 2025 D-20 booklet", "https://otr.cfo.dc.gov/sites/default/files/dc/sites/otr/publication/attachments/2025_D-20_Book_Final_wLinks_02272026.pdf"),
         ("DC OTR: franchise tax FAQ", "https://otr.cfo.dc.gov/page/franchise-tax-faqs")],
        confirm=True,
    ),
    _state(
        "FL", "Florida", "none",
        "No, not for an association that files the 1120-H.",
        "Florida doesn't require a state income tax return from an association that files federal "
        "Form 1120-H. If the association files the regular federal Form 1120 instead, Florida wants "
        "Form F-1120 every year, even when no tax is owed. The Sunbiz annual report is separate and "
        "isn't a tax return.",
        [],
        "",
        [("Florida DOR: corporate income tax FAQ", "https://floridarevenue.com/faq/Pages/FAQDetails.aspx?FAQID=1302")],
        extra="For a year that goes on federal Form 1120, we prepare the Florida F-1120 for $100.",
    ),
    _state(
        "GA", "Georgia", "every_year",
        "Yes. Georgia Form 600 every year.",
        "Georgia expects an association that files the federal 1120-H to file Georgia Form 600 every "
        "year, with a full copy of the federal return. Tax applies to any taxable income, usually "
        "interest, and an association that isn't organized for profit says so on the return and owes "
        "no net worth tax.",
        [("Form 600", "Georgia corporation tax return, with a full copy of the 1120-H")],
        "April 15 for a calendar-year association.",
        [("Georgia DOR: C corporation FAQ", "https://dor.georgia.gov/c-corporations-faq"),
         ("Georgia IT-611 instructions (2025)", "https://dor.georgia.gov/document/document/2025-it611-corporate-income-tax-instruction-booklet/download")],
    ),
    _state(
        "HI", "Hawaii", "every_year",
        "Yes. Hawaii Form N-30 every year.",
        "Hawaii follows the federal treatment of homeowners associations but wants its own return, so "
        "an association that files the 1120-H also files Hawaii Form N-30 each year. Assessments used "
        "for common expenses generally aren't taxed; tax usually falls only on interest.",
        [("Form N-30", "Hawaii corporation income tax return")],
        "April 20 for a calendar-year association.",
        [("Hawaii Form N-30 instructions", "https://files.hawaii.gov/tax/forms/current/n30ins.pdf")],
    ),
    _state(
        "ID", "Idaho", "every_year",
        "Yes. Idaho Form 41 every year, with a $10 fee.",
        "Idaho requires an association to file Form 41 every year with a copy of the federal return. "
        "Even with no taxable income, the association pays Idaho's $10 permanent building fund tax. The "
        "$20 minimum tax applies only when there is federal taxable income.",
        [("Form 41", "Idaho corporation income tax return, with a copy of the 1120-H")],
        "April 15 for a calendar-year association.",
        [("Idaho State Tax Commission: income tax for corporations", "https://tax.idaho.gov/taxes/income-tax/business-income/guides-for-certain-businesses/income-tax-for-corporations/")],
    ),
    _state(
        "IL", "Illinois", "every_year",
        "Yes. Illinois Form IL-1120 every year.",
        "Illinois requires an association that files the federal 1120-H to also file Form IL-1120 every "
        "year. Tax is figured on the same taxable income as the federal return, usually interest and "
        "other non-member income.",
        [("Form IL-1120", "Illinois corporation income and replacement tax return")],
        "April 15 for a calendar-year association.",
        [("Illinois DOR: associations filing 1120-H", "https://tax.illinois.gov/questionsandanswers/answer.458.html"),
         ("Illinois IL-1120 instructions", "https://tax.illinois.gov/content/dam/soi/en/web/tax/forms/incometax/documents/currentyear/business/corporate/il-1120-instr.pdf")],
    ),
    _state(
        "IN", "Indiana", "every_year",
        "Yes. Indiana Form IT-20 every year, even with no tax.",
        "Indiana requires an association that files the federal 1120-H to file its regular corporate "
        "return, Form IT-20, every year, even when no tax is due. A zero-tax return filed late can still "
        "draw a penalty, so it pays to file on time.",
        [("Form IT-20", "Indiana corporation income tax return")],
        "May 15 for a calendar-year association.",
        [("Indiana DOR: corporate tax forms", "https://secure.in.gov/dor/tax-forms/corporate/current-corporatepartnership")],
    ),
    _state(
        "IA", "Iowa", "every_year",
        "Yes. Iowa Form IA 1120 every year.",
        "Iowa taxes a homeowners association the same way the federal government does, and Iowa "
        "corporations file a return each year whether or not they have income. An association that "
        "files the federal 1120-H files Iowa Form IA 1120.",
        [("Form IA 1120", "Iowa corporation income tax return")],
        "April 30 for a calendar-year association.",
        [("Iowa DOR: corporation income tax instructions", "https://revenue.iowa.gov/media/4372/download")],
    ),
    _state(
        "KS", "Kansas", "every_year",
        "Yes. Kansas Form K-120 every year.",
        "Kansas wants a return from every corporation that files a federal income tax return and has "
        "Kansas income, even when no tax is due. An association that files the 1120-H falls in that "
        "group and files Form K-120.",
        [("Form K-120", "Kansas corporation income tax return")],
        "May 15 for a calendar-year association, with any tax paid by April 15.",
        [("Kansas corporate income tax booklet", "https://ksrevenue.gov/pdf/corpbook2026.pdf")],
    ),
    _state(
        "KY", "Kentucky", "every_year",
        "Yes. Kentucky Form 720 every year.",
        "Kentucky expects an association that files the federal 1120-H to file Form 720 each year. "
        "Associations don't owe Kentucky's limited liability entity tax, but taxable income, usually "
        "interest, is taxed at Kentucky's corporate rate.",
        [("Form 720", "Kentucky corporation income tax return")],
        "April 15 for a calendar-year association.",
        [("Kentucky DOR: corporation tax FAQ", "https://revenue.ky.gov/Business/Corporation-Income-and-Limited-Liability-Entity-Tax/pages/corporation-llc-pass-through-tax-faqs.aspx")],
    ),
    _state(
        "LA", "Louisiana", "every_year",
        "Yes. Louisiana Form CIT-620 every year.",
        "Louisiana expects an incorporated homeowners or condo association to file a corporate income "
        "tax return every year, even as a nonprofit that owes nothing. Tax applies to the same income "
        "the 1120-H taxes, mostly interest. Louisiana's old corporate franchise tax no longer applies "
        "going forward.",
        [("Form CIT-620", "Louisiana corporation income tax return")],
        "May 15 for a calendar-year association.",
        [("Louisiana LDR: does a nonprofit HOA file?", "https://revenue.louisiana.gov/tax-education-and-faqs/faqs/corporation-income-franchise-taxes/is-a-homeowners-association-hoa-that-is-a-nonprofit-required-to-file-a-corporation-income-tax-return-with-the-state/")],
    ),
    _state(
        "ME", "Maine", "if_taxable",
        "Only when the 1120-H shows taxable income.",
        "Maine wants a return from an association only when its federal 1120-H shows taxable income, "
        "such as interest above the $100 deduction. Then the association files Maine Form 1120ME with "
        "a copy of the federal return.",
        [("Form 1120ME", "Maine corporate income tax return, when the 1120-H shows taxable income")],
        "May 15 for a calendar-year association.",
        [("Maine 1120ME general instructions (2025)", "https://www.maine.gov/revenue/sites/maine.gov.revenue/files/inline-files/25_1120me_gen_instr_w_cover_pg.pdf")],
    ),
    _state(
        "MD", "Maryland", "every_year",
        "Yes. Maryland Form 500 every year.",
        "Maryland has no separate exemption for homeowners or condo associations, so an incorporated "
        "association files Maryland Form 500 every year, even when it owes nothing. Tax applies to the "
        "same taxable income shown on the 1120-H, usually interest.",
        [("Form 500", "Maryland corporation income tax return")],
        "April 15 for a calendar-year association.",
        [("Maryland Form 500 (2025)", "https://www.marylandcomptroller.gov/content/dam/mdcomp/tax/forms/2025/500.pdf")],
    ),
    _state(
        "MA", "Massachusetts", "every_year",
        "Yes. Which return depends on whether the association is incorporated.",
        "An incorporated association files a Massachusetts corporate excise return every year and pays "
        "at least the $456 minimum. Most condominium associations aren't incorporated, and they file "
        "the simpler Form 3M when they have more than $100 of interest or other non-member income. "
        "Massachusetts doesn't allow the federal $100 deduction, so small interest can still be taxed.",
        [("Form 355", "Corporate excise return, for an incorporated association"),
         ("Form 3M", "Return for an unincorporated association with more than $100 of non-member income")],
        "April 15 for a calendar-year association.",
        [("Massachusetts TIR 10-3: unincorporated homeowners associations", "https://www.mass.gov/technical-information-release/tir-10-3-taxation-of-unincorporated-homeowners-associations"),
         ("Massachusetts Directive 86-6: incorporated homeowners associations", "https://www.mass.gov/directive/directive-86-6-homeowners-associations-incorporated")],
    ),
    _state(
        "MI", "Michigan", "if_taxable",
        "Rarely. Only large associations ever file.",
        "Most Michigan associations don't file a state income tax return. Michigan's corporate income "
        "tax return is required only from an organization with at least $350,000 of gross receipts "
        "that would owe more than $100 of tax, and a typical association's interest income keeps it well "
        "under that.",
        [("Form 4891", "Michigan corporate income tax return, for the rare association that crosses both thresholds")],
        "April 30 for a calendar-year association, when a return is needed.",
        [("Michigan Treasury: CIT filing requirements", "https://www.michigan.gov/taxes/business-taxes/cit/detail/michigan-corporate-income-tax-cit/filing-requirements")],
    ),
    _state(
        "MN", "Minnesota", "every_year",
        "Yes. Minnesota Form M4NP every year.",
        "Minnesota requires an association that files the federal 1120-H to file Form M4NP each year "
        "with a full copy of the federal return. Tax applies only to taxable non-member income such as "
        "interest, and Minnesota doesn't allow the federal $100 deduction.",
        [("Form M4NP", "Minnesota unrelated business income tax return, with a copy of the 1120-H")],
        "April 15 for a calendar-year association.",
        [("Minnesota M4NP instructions (2025)", "https://www.revenue.state.mn.us/sites/default/files/2025-10/m4np-inst-25.pdf")],
    ),
    _state(
        "MS", "Mississippi", "every_year",
        "Usually. Form 83-105 every year, typically with no tax.",
        "Mississippi wants a corporate income and franchise tax return each year from every corporation "
        "formed or registered there, and it has no separate rule for associations. In practice an "
        "association's tax is usually zero. We confirm the association's status before filing.",
        [("Form 83-105", "Mississippi corporate income and franchise tax return")],
        "April 15 for a calendar-year association.",
        [("Mississippi DOR: corporate income and franchise tax forms", "https://dor.ms.gov/business/corporate-income-and-franchise-tax-forms")],
        confirm=True,
    ),
    _state(
        "MO", "Missouri", "if_taxable",
        "Only when taxable income is $100 or more.",
        "Missouri taxes associations on the same income the 1120-H taxes, mostly interest. If that "
        "income is $100 or more for the year, the association files Missouri Form MO-1120 with a copy "
        "of the 1120-H. There is no minimum tax.",
        [("Form MO-1120", "Missouri corporation income tax return, when taxable income is $100 or more")],
        "April 15 for a calendar-year association.",
        [("Missouri DOR: corporation income tax FAQ", "https://dor.mo.gov/faq/taxation/business/corporation-income.html")],
    ),
    _state(
        "MT", "Montana", "none",
        "No yearly return once Montana approves the exemption.",
        "Montana treats homeowners associations as exempt, but only after the association applies once "
        "on Form EXPT with a copy of its 1120-H. Once approved, a typical association has no yearly "
        "Montana return. An association that never applied is expected to file Montana Form CIT every "
        "year and pay at least $50.",
        [("Form EXPT", "One-time request for Montana exempt status")],
        "",
        [("Montana DOR: tax-exempt entities", "https://revenue.mt.gov/taxes/tax-exempt-entities/")],
        extra="If your association never filed Form EXPT, tell us. We can look at what Montana expects "
              "for the years before approval.",
    ),
    _state(
        "NE", "Nebraska", "every_year",
        "Usually. Nebraska Form 1120N every year.",
        "Nebraska's corporate income tax starts from federal taxable income, and Nebraska has no "
        "separate exemption for associations. An association that files the 1120-H generally files "
        "Form 1120N each year with a copy of the 1120-H, usually showing little or no tax. We confirm "
        "the association's status before filing.",
        [("Form 1120N", "Nebraska corporation income tax return, with a copy of the 1120-H")],
        "April 15 for a calendar-year association.",
        [("Nebraska corporation income tax booklet (2025)", "https://revenue.nebraska.gov/sites/default/files/doc/tax-forms/2025/f_Corp_Booklet.pdf")],
        confirm=True,
    ),
    _state(
        "NV", "Nevada", "none",
        "No. Nevada has no corporate income tax.",
        "Nevada has no corporate income tax, so an association files nothing with the state for its "
        "1120-H. Nevada's Commerce Tax starts above $4 million of revenue and leaves out Nevada nonprofit "
        "corporations, which is how most associations are organized.",
        [],
        "",
        [("Nevada Department of Taxation: Commerce Tax FAQ", "https://tax.nv.gov/faqs/commerce-tax-faqs/")],
    ),
    _state(
        "NH", "New Hampshire", "other",
        "No income tax return, but a large association can owe the Business Enterprise Tax.",
        "New Hampshire has no regular income tax return for a nonprofit association that files the "
        "1120-H. A larger association may still owe the Business Enterprise Tax once its revenue, or its "
        "wages and interest paid, passes about $298,000 a year. We look at the association's numbers "
        "before filing.",
        [("Business Enterprise Tax return", "Only for an association above the Business Enterprise Tax threshold")],
        "May 15 for a calendar-year association, when a return is needed.",
        [("New Hampshire DRA: Business Enterprise Tax FAQ", "https://www.revenue.nh.gov/resource-center/frequently-asked-questions/business-enterprise-tax")],
        confirm=True,
    ),
    _state(
        "NJ", "New Jersey", "none",
        "No, for an association set up as a nonprofit corporation.",
        "New Jersey exempts associations organized and run as nonprofit corporations, so a typical New "
        "Jersey HOA or condo association files no state income tax return for its 1120-H. It still "
        "files its yearly nonprofit annual report, which isn't a tax return.",
        [],
        "",
        [("New Jersey Division of Taxation: corporation types", "https://www.nj.gov/treasury/taxation/cbt/corptypes.shtml")],
    ),
    _state(
        "NM", "New Mexico", "every_year",
        "Yes. New Mexico Form CIT-1 every year, with a $50 franchise tax.",
        "New Mexico charges every corporation a $50 yearly franchise tax, and associations don't get the "
        "charity exemption. An association that files the 1120-H files Form CIT-1 each year, pays the "
        "$50, and pays income tax on any taxable interest.",
        [("Form CIT-1", "New Mexico corporate income and franchise tax return")],
        "April 15 for a calendar-year association; April 30 when filed electronically.",
        [("New Mexico TRD: filing requirements", "https://www.tax.newmexico.gov/businesses/corporate-income-franchise-tax-overview/filing-requirements/")],
    ),
    _state(
        "NY", "New York", "every_year",
        "Yes. New York Form CT-3 every year, often with no tax.",
        "New York expects an association that files the 1120-H to file a corporation franchise tax "
        "return, Form CT-3, every year. If the 1120-H shows no taxable income, the association owes "
        "nothing, not even New York's usual minimum, but it still files.",
        [("Form CT-3", "New York general business corporation franchise tax return")],
        "April 15 for a calendar-year association.",
        [("New York CT-3 instructions", "https://www.tax.ny.gov/pdf/current_forms/ct/ct3i.pdf")],
    ),
    _state(
        "NC", "North Carolina", "none",
        "No, for a residential association.",
        "North Carolina exempts nonprofit residential homeowners, condominium and cooperative housing "
        "associations from its corporate income and franchise taxes, so a typical association has no "
        "North Carolina return. An association that includes commercial property or is organized for "
        "profit doesn't qualify and files the regular corporate return, Form CD-405.",
        [],
        "",
        [("NCDOR: state taxation and nonprofit organizations", "https://www.ncdor.gov/documents/files/state-taxation-and-nonprofit-organizations/open")],
    ),
    _state(
        "ND", "North Dakota", "if_taxable",
        "Only when the 1120-H shows taxable income.",
        "North Dakota follows the federal treatment, so tax applies only to the income that is taxable "
        "on the 1120-H, usually interest. When there is taxable income, the association files North "
        "Dakota Form 40 with a full copy of the federal return. There is no minimum tax.",
        [("Form 40", "North Dakota corporation income tax return, when the 1120-H shows taxable income")],
        "April 15 for a calendar-year association.",
        [("North Dakota corporation income tax booklet (2025)", "https://www.tax.nd.gov/sites/default/files/documents/forms/business/corporate-income/2025-corp/28714-corp-income-tax-booklet-2025.pdf")],
    ),
    _state(
        "OH", "Ohio", "none",
        "No. Ohio has no corporate income tax.",
        "Ohio has no state corporate income tax, so an association that files the 1120-H has no Ohio "
        "income tax return. Ohio's gross receipts tax doesn't apply to nonprofit organizations and "
        "leaves out homeowners and condominium association dues.",
        [],
        "",
        [("Ohio Department of Taxation: Commercial Activity Tax", "https://tax.ohio.gov/business/commercial-activity-tax/commercial-activity-tax")],
    ),
    _state(
        "OK", "Oklahoma", "every_year",
        "Yes. Oklahoma Form 512 every year, filed electronically.",
        "Oklahoma follows the federal treatment, so the association is taxed only on income that is "
        "taxable on its 1120-H, usually interest. Oklahoma still wants a return every year from every "
        "corporation doing business there, filed electronically with a copy of the federal return.",
        [("Form 512", "Oklahoma corporation income tax return")],
        "May 15 for a calendar-year association.",
        [("Oklahoma Form 512 packet", "https://oklahoma.gov/content/dam/ok/en/tax/documents/forms/businesses/corporate-income-tax/current/512-Pkt.pdf")],
    ),
    _state(
        "OR", "Oregon", "if_taxable",
        "A copy of the 1120-H every year; Form OR-20 only with taxable income.",
        "Oregon follows the federal treatment of homeowners associations. The association sends Oregon "
        "a copy of its 1120-H each year. If the association has taxable income such as interest, it "
        "files Form OR-20 with that copy and pays at least the $150 minimum tax.",
        [("Copy of Form 1120-H", "Sent to Oregon every year"),
         ("Form OR-20", "Oregon corporation excise tax return, when there is taxable income")],
        "May 15 for a calendar-year association.",
        [("Oregon Form OR-20 instructions (2025)", "https://www.oregon.gov/DOR/forms/FormsPubs/form-or-20-instructions_102-020-1_2025.pdf")],
    ),
    _state(
        "PA", "Pennsylvania", "none",
        "No, for an association set up as a nonprofit corporation.",
        "Pennsylvania's corporate net income tax doesn't apply to nonprofit corporations, and the "
        "Department of Revenue lists qualifying homeowners associations as exempt. A typical association "
        "organized as a nonprofit corporation has no Pennsylvania return to file.",
        [],
        "",
        [("Pennsylvania DOR: corporate net income tax", "https://www.pa.gov/agencies/revenue/resources/tax-types-and-information/corporation-taxes/corporate-net-income-tax")],
    ),
    _state(
        "RI", "Rhode Island", "check",
        "It depends. Rhode Island's guidance points both ways.",
        "Rhode Island has a corporate tax with a $400 minimum, and its official guidance doesn't speak "
        "to homeowners or condo associations directly. Associations formed under Rhode Island's "
        "nonprofit corporation law appear to fall outside the tax, but the state's nonprofit page says "
        "nonprofits without federal tax exemption owe the $400 minimum. We look at your association "
        "before filing and tell you which applies.",
        [("Form RI-1120C", "Rhode Island business corporation tax return, if one is owed")],
        "April 15 for a calendar-year association, when a return is owed.",
        [("Rhode Island Division of Taxation: corporate filing requirements", "https://tax.ri.gov/tax-sections/corporate-tax/tax-filing-requirements"),
         ("Rhode Island Secretary of State: nonprofit business taxes", "https://www.sos.ri.gov/divisions/business-services/non-profit/pay-your-business-taxes")],
    ),
    _state(
        "SC", "South Carolina", "if_taxable",
        "Only when the 1120-H shows taxable income.",
        "South Carolina follows the federal treatment of homeowners associations. An association with no "
        "taxable income has no South Carolina return. One with taxable income, usually interest, files "
        "Form SC1120 with a copy of its 1120-H and doesn't pay the corporate license fee.",
        [("Form SC1120", "South Carolina corporation income tax return, when the 1120-H shows taxable income")],
        "April 15 for a calendar-year association.",
        [("South Carolina SC1120 instructions", "https://dor.sc.gov/sites/dor/files/forms/SC1120I.pdf")],
    ),
    _state(
        "SD", "South Dakota", "none",
        "No. South Dakota has no corporate income tax.",
        "South Dakota has no corporate income tax, so an association that files the 1120-H has no state "
        "income tax return. Its only routine state filing is the annual report with the Secretary of "
        "State, which isn't a tax return.",
        [],
        "",
        [("South Dakota DOR: business taxes", "https://dor.sd.gov/businesses/taxes/")],
    ),
    _state(
        "TN", "Tennessee", "if_taxable",
        "Only when the 1120-H shows taxable income.",
        "Tennessee doesn't tax associations on their dues and assessments. If the 1120-H shows taxable "
        "income, usually interest, Tennessee's franchise and excise tax can apply to it, and the "
        "association registers and files Form FAE170 online. An association with no taxable income on "
        "the federal return generally files nothing.",
        [("Form FAE170", "Tennessee franchise and excise tax return, filed online, when there is taxable income")],
        "April 15 for a calendar-year association.",
        [("Tennessee DOR: exempt entities", "https://www.tn.gov/revenue/taxes/franchise---excise-tax/exemptions/exempt-entities.html"),
         ("Tennessee FAE170 instructions (2025)", "https://www.tn.gov/content/dam/tn/revenue/documents/forms/fae/fae170instructions2025.pdf")],
    ),
    _state(
        "TX", "Texas", "other",
        "No income tax return. A one-time exemption keeps the association out of franchise tax.",
        "Texas has no income tax, but nonprofit corporations, associations included, fall under the "
        "franchise tax unless they're exempt. Most associations qualify for the homeowners association "
        "exemption by applying once to the Comptroller, after which no yearly franchise reports are "
        "needed. An association that never applied files a yearly information report, though it owes "
        "no tax unless its revenue tops $2.65 million.",
        [("Form AP-206", "One-time application for the Texas homeowners association exemption"),
         ("Public Information Report", "Yearly franchise report, only for an association without the exemption")],
        "May 15 each year, for an association without the exemption.",
        [("Texas Comptroller: HOA exemption", "https://comptroller.texas.gov/taxes/exempt/hoa.php"),
         ("Texas Comptroller: franchise tax", "https://comptroller.texas.gov/taxes/franchise/")],
        extra="Not sure whether your association ever applied? Tell us, and we'll look it up before "
              "filing season.",
    ),
    _state(
        "UT", "Utah", "if_taxable",
        "Only when the 1120-H shows taxable income.",
        "Utah taxes an association only on the same taxable income shown on its 1120-H, usually "
        "interest. If the federal return shows taxable income, the association files the short Utah "
        "return, Form TC-20MC, with a copy of the 1120-H. If it shows none, no Utah return is needed, "
        "and Utah's $100 minimum tax doesn't apply to associations.",
        [("Form TC-20MC", "Utah return for associations, when the 1120-H shows taxable income")],
        "April 15 for a calendar-year association.",
        [("Utah TC-20MC instructions", "https://files.tax.utah.gov/tax/forms/current/tc-20mcinst.pdf")],
    ),
    _state(
        "VT", "Vermont", "every_year",
        "Yes. Vermont Form CO-411 every year.",
        "Vermont expects associations organized or operating there to file a corporate income tax "
        "return each year with a copy of the 1120-H. By checking the association box, the association "
        "avoids Vermont's minimum tax and pays tax only on the same taxable income shown on the "
        "federal return, so many owe nothing.",
        [("Form CO-411", "Vermont corporate income tax return, with a copy of the 1120-H")],
        "April 15 for a calendar-year association.",
        [("Vermont Department of Taxes: corporate income tax", "https://tax.vermont.gov/business/corporate-income-tax")],
    ),
    _state(
        "VA", "Virginia", "every_year",
        "Yes. Virginia Form 500 every year, filed electronically.",
        "Virginia requires associations to file a corporate income tax return every year, even when "
        "they owe nothing. Tax is due only on the same taxable income shown on the 1120-H, usually "
        "interest, and an association with no tax due can use the short electronic Form 500EZ.",
        [("Form 500 or 500EZ", "Virginia corporation income tax return, filed electronically with a copy of the 1120-H")],
        "April 15 for a calendar-year association.",
        [("Virginia Tax: ruling on homeowners associations", "https://www.tax.virginia.gov/laws-rules-decisions/rulings-tax-commissioner/89-345")],
    ),
    _state(
        "WA", "Washington", "other",
        "No income tax return. B&O tax only for business beyond common-area upkeep.",
        "Washington has no income tax, so the 1120-H has no Washington counterpart. An association that "
        "only collects dues for upkeep of common property usually has no state excise tax returns. One "
        "that sells things or provides services beyond common-area upkeep may need to register and "
        "report business and occupation tax.",
        [],
        "",
        [("Washington DOR: homeowners associations", "https://www.dor.wa.gov/forms-publications/publications-subject/tax-topics/homeowners-associations")],
    ),
    _state(
        "WV", "West Virginia", "check",
        "Most likely only when the 1120-H shows taxable income.",
        "West Virginia generally follows the federal treatment of organizations that are exempt from "
        "federal tax, and it taxes only income that is taxed federally. An association with no taxable "
        "income on its 1120-H most likely has nothing to file; one with taxable income, usually "
        "interest, should expect to file Form CIT-120. We confirm before filing.",
        [("Form CIT-120", "West Virginia corporation net income tax return, when one is owed")],
        "April 15 for a calendar-year association, when a return is owed.",
        [("West Virginia CIT-120 instructions (2025)", "https://tax.wv.gov/Documents/CIT/2025/cit120.instructions.2025.pdf")],
    ),
    _state(
        "WI", "Wisconsin", "check",
        "It depends on how Wisconsin treats the association.",
        "Wisconsin doesn't follow the federal 1120-H election. An association is either treated as an "
        "exempt nonprofit, and usually files nothing, or as a regular corporation, and files a Wisconsin "
        "Form 4 electronically every year. Which one fits depends on the association's facts, so we "
        "look before filing.",
        [("Form 4", "Wisconsin corporation franchise or income tax return, when the association is treated as a corporation"),
         ("Form 4T", "Exempt organization return, for taxable income of an exempt association")],
        "April 15 for Form 4 and May 15 for Form 4T, for a calendar-year association.",
        [("Wisconsin DOR: corporation FAQ", "https://www.revenue.wi.gov/Pages/FAQS/ise-crpginfo.aspx")],
    ),
    _state(
        "WY", "Wyoming", "none",
        "No. Wyoming has no corporate income tax.",
        "Wyoming has no corporate income tax, so an association that files the 1120-H has no state "
        "income tax return. Its only routine state filing is the annual report with the Secretary of "
        "State, which isn't a tax return.",
        [],
        "",
        [("Wyoming Business Council: business resources", "https://wyomingbusiness.org/why-wyoming/business-resources/")],
    ),
]

BY_SLUG = {s["slug"]: s for s in STATE_TAXES}
BY_CODE = {s["code"]: s for s in STATE_TAXES}


def states_in_group(group):
    return [s for s in STATE_TAXES if s["group"] == group]


def may_owe_state_return(state):
    """True when a typical association in the state can have a state return for us to prepare."""
    return state["group"] in ("every_year", "if_taxable", "check") or state["code"] == "NH"


def price_text(state):
    name = state["name"]
    if may_owe_state_return(state):
        return (f"Dynamite Management prepares federal Form 1120-H for ${FEDERAL_PRICE} flat. When {name} "
                f"wants a state return, it's ${STATE_PRICE} more, so ${FEDERAL_PRICE + STATE_PRICE} for both. "
                f"The returns come back ready for an officer to sign.")
    if state["group"] == "other":
        return (f"Dynamite Management prepares federal Form 1120-H for ${FEDERAL_PRICE} flat. {name} has no "
                f"income tax return to go with it. If the association needs another {name} filing, we tell "
                f"you what it costs before we start.")
    return (f"Dynamite Management prepares federal Form 1120-H for ${FEDERAL_PRICE} flat. {name} doesn't want a "
            f"state return for it, so ${FEDERAL_PRICE} is the whole bill.")


def faqs(state):
    """Question and answer pairs, shown on the page and in its FAQPage structured data."""
    name = state["name"]
    items = [(f"Does a {name} HOA have to file a state tax return?", f"{state['answer']} {state['summary']}")]
    if state["due"]:
        items.append((f"When is the {name} return due?",
                      f"{state['due']} The federal Form 1120-H is due April 15 for a calendar-year association."))
    else:
        items.append((f"What does a {name} association file for its taxes?",
                      f"Federal Form 1120-H, due April 15 for a calendar-year association. {name} has no state "
                      f"income tax return to go with it."))
    items.append((f"How much does it cost to prepare a {name} HOA's tax returns?", price_text(state)))
    items.append(("Which associations file Form 1120-H?",
                  "Most homeowners and condominium associations. Form 1120-H is the two-page federal return "
                  "that leaves member assessments out of income and taxes what is left, usually interest on the "
                  "bank balances. Each year the association chooses it by filing it on time."))
    return items
